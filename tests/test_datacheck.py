"""datacheck.check, `ct.py data check` and the `data` row of setup_write --status."""
import contextlib
import importlib
import io
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _root  # noqa: E402,F401
from _persona import FIXTURES, init_repo, persona_home  # noqa: E402
from _setup import use_home  # noqa: E402

import datacheck  # noqa: E402
import pack  # noqa: E402
import paths  # noqa: E402
import repo  # noqa: E402
import setup_write  # noqa: E402


def rows(home, pk):
    return {r.name: r for r in datacheck.check(home, pk)}


class DataCheckTest(unittest.TestCase):
    def setUp(self):
        self.home = persona_home()
        use_home(self, self.home)
        self.pk = pack.load(self.home / "pack.yaml", paths.sectors_dir())
        self.data = self.home / "data"

    def fill(self, wage_file="ALC_Export.csv"):
        (self.data / "lca").mkdir(parents=True, exist_ok=True)
        (self.data / "oflc").mkdir(parents=True, exist_ok=True)
        (self.data / "lca" / "LCA_FY2030.xlsx").write_bytes(b"")
        (self.data / "oflc" / wage_file).write_text("x", encoding="utf-8")
        (self.data / "oflc" / "Geography.csv").write_text("x", encoding="utf-8")

    def load_wages(self, soc="15-2051"):
        r = init_repo(repo.Repo(self.home / "tracker.db"))
        r.replace_wages([soc], [("1", "Area", soc, 1, 2, 3, 4)])

    def test_fresh_home_all_missing(self):
        r = rows(self.home, self.pk)
        for name in ("lca", "oflc", "wages"):
            self.assertFalse(r[name].ok, name)
        self.assertIn(datacheck.LCA_URL, r["lca"].fix)
        self.assertIn(str(self.home), r["lca"].fix)
        self.assertIn("ALC_Export.csv", r["oflc"].fix)
        self.assertIn("Geography.csv", r["oflc"].fix)
        self.assertIn(datacheck.OFLC_URL, r["oflc"].fix)
        self.assertIn("python3 engine/ct.py init", r["wages"].fix)
        self.assertFalse((self.home / "tracker.db").exists())

    def test_acwia_pack_needs_edc(self):
        data = yaml.safe_load((self.home / "pack.yaml").read_text(encoding="utf-8"))
        data["wage_source"] = "acwia"
        (self.home / "pack.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")
        pk = pack.load(self.home / "pack.yaml", paths.sectors_dir())
        r = rows(self.home, pk)
        self.assertIn("EDC_Export.csv", r["oflc"].fix)
        self.assertNotIn("ALC_Export.csv", r["oflc"].fix)

    def test_no_pack(self):
        r = rows(self.home, None)
        self.assertFalse(r["pack"].ok)
        self.assertIn("/setup pack", r["pack"].fix)
        self.assertNotIn("oflc", r)
        self.assertNotIn("wages", r)
        self.assertIn("lca", r)

    def test_wages_missing_soc(self):
        self.fill()
        self.load_wages("29-1141")
        r = rows(self.home, self.pk)
        self.assertFalse(r["wages"].ok)
        self.assertIn("wages-load", r["wages"].fix)

    def test_all_present(self):
        self.fill()
        self.load_wages()
        r = rows(self.home, self.pk)
        self.assertTrue(all(x.ok for x in r.values()), r)
        self.assertIn("LCA_FY2030.xlsx", r["lca"].detail)
        import ct
        ct = importlib.reload(ct)
        out = ct.main(["data", "check"])
        self.assertNotIn("MISSING", out)

    def test_ct_data_check_missing_exits_without_db(self):
        os.environ["CT_DB"] = str(self.home / "nodb" / "x.db")
        self.addCleanup(os.environ.pop, "CT_DB", None)
        import ct
        ct = importlib.reload(ct)
        with self.assertRaises(SystemExit) as cm:
            ct.main(["data", "check"])
        self.assertIn("MISSING  lca", str(cm.exception.code))
        self.assertFalse((self.home / "tracker.db").exists())

    def test_status_data_row(self):
        def status_line():
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                setup_write.main(["--status"])
            return [ln for ln in out.getvalue().splitlines() if ln.startswith("data")][0]
        self.assertRegex(status_line(), r"^data\s+missing\s.*run: python3 engine/ct.py data check")
        self.fill()
        self.load_wages()
        self.assertRegex(status_line(), r"^data\s+done")

    def test_status_missing_home_creates_nothing(self):
        gone = self.home.parent / "nothere"
        use_home(self, gone)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            setup_write.main(["--status"])
        self.assertFalse(gone.exists())
        self.assertRegex(out.getvalue(), r"data\s+missing")


if __name__ == "__main__":
    unittest.main()
