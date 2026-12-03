"""setup_write.py: the pack section (with the rarely-sponsored stop) and --status."""
import contextlib
import io
import sys
import unittest
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _root import ROOT  # noqa: E402,F401
from _setup import answers_copy, fresh_home, use_home  # noqa: E402

import pack  # noqa: E402
import paths  # noqa: E402
import person  # noqa: E402
import setup_write  # noqa: E402
from kitsetup import status  # noqa: E402


def run(*argv) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = setup_write.main([str(a) for a in argv])
    return code, out.getvalue()


def edit_draft(path: Path, **changes) -> None:
    draft = path.parent / "pack.yaml"
    data = yaml.safe_load(draft.read_text(encoding="utf-8"))
    for key, value in changes.items():
        if value is None:
            data.pop(key, None)
        else:
            data[key] = value
    draft.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


class PackSectionTest(unittest.TestCase):
    def setUp(self):
        self.home = fresh_home()
        use_home(self, self.home)

    def test_full_corporate_run(self):
        path = answers_copy("corporate", self.home)
        code, out = run(path)
        self.assertEqual(code, 0, out)
        pack.load(paths.pack(), paths.sectors_dir())
        self.assertEqual(person.load().default_soc, "15-2051")
        self.assertEqual(paths.pack().read_text(encoding="utf-8"),
                         (path.parent / "pack.yaml").read_text(encoding="utf-8"))

    def test_invalid_draft_lists_problems(self):
        path = answers_copy("corporate", self.home)
        edit_draft(path, sector="government", sources_cited=None)
        code, out = run(path, "--section", "pack")
        self.assertEqual(code, 1, out)
        lines = [ln for ln in out.splitlines() if ln]
        self.assertTrue(all(ln.startswith("pack: pack.yaml:") for ln in lines), out)
        self.assertIn("sector", out)
        self.assertIn("sources_cited", out)
        self.assertFalse(paths.pack().exists())

    def test_sector_mismatch(self):
        path = answers_copy("corporate", self.home)
        targets = yaml.safe_load(path.read_text(encoding="utf-8"))
        targets["targets"]["sector"] = "academia"
        path.write_text(yaml.safe_dump(targets, sort_keys=False), encoding="utf-8")
        code, out = run(path)
        self.assertEqual(code, 1, out)
        self.assertIn("pack.sector:", out)
        self.assertIn("the pack says corporate, targets say academia", out)

    def test_sector_mismatch_against_settings_on_disk(self):
        path = answers_copy("corporate", self.home)
        self.assertEqual(run(path, "--section", "visa", "--section", "targets")[0], 0)
        edit_draft(path, sector="healthcare")
        code, out = run(path, "--section", "pack")
        self.assertEqual(code, 1, out)

    def test_rare_stops_until_acknowledged(self):
        path = answers_copy("corporate", self.home)
        edit_draft(path, visa_notes={"h1b_fit": "rare"})
        code, out = run(path)
        self.assertEqual(code, 3, out)
        self.assertIn("rarely sponsored", out)
        self.assertFalse(paths.pack().exists())
        self.assertFalse(self.home.exists())
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        data["pack"]["rare_ack"] = True
        path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
        code, out = run(path)
        self.assertEqual(code, 0, out)

    def test_problems_win_over_stop(self):
        path = answers_copy("corporate", self.home)
        edit_draft(path, visa_notes={"h1b_fit": "rare"})
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        data["visa"]["route"] = "nonsense"
        path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
        self.assertEqual(run(path)[0], 1)

    def test_missing_draft(self):
        path = answers_copy("corporate", self.home)
        (path.parent / "pack.yaml").unlink()
        code, out = run(path, "--section", "pack")
        self.assertEqual(code, 1, out)
        self.assertIn("pack:", out)


class StatusTest(unittest.TestCase):
    def setUp(self):
        self.home = fresh_home()
        use_home(self, self.home)

    def test_status_fresh_and_full(self):
        code, out = run("--status")
        self.assertEqual(code, 2, out)
        self.assertFalse(self.home.exists())
        rows = {r.section: r for r in status.status(self.home)}
        for name in ("about", "contact", "visa", "targets", "pack", "forms", "tracker"):
            self.assertEqual(rows[name].state, "missing", name)
            self.assertIn("/setup", rows[name].detail)
        self.assertEqual(rows["links"].state, "optional")
        self.assertEqual(rows["data"].state, "missing")
        self.assertIn("python3 engine/ct.py data check", rows["data"].detail)

        forms = {"standard": {"workAuthorization": True, "sponsorshipNeeded": True, "visaType": "OPT",
                              "willingToRelocate": True}, "custom": [], "approved": True, "outbound": "ask"}
        path = answers_copy("corporate", self.home, forms=forms)
        self.assertEqual(run(path)[0], 0)
        code, out = run("--status")
        self.assertEqual(code, 2, out)
        rows = {r.section: r for r in status.status(self.home)}
        for name in ("about", "contact", "visa", "targets", "pack", "forms", "tracker"):
            self.assertEqual(rows[name].state, "done", (name, rows[name]))
        self.assertEqual([n for n, r in rows.items() if r.state == "missing"], ["mira", "data"])
        (self.home / ".autofill_token").write_text("t" * 40, encoding="utf-8")
        import mira
        import repo as repo_module
        repo_module.Repo(self.home / "tracker.db").record_extension_connected(mira.token_fingerprint("t" * 40))
        code, out = run("--status")
        self.assertEqual(code, 2, out)
        rows = {r.section: r for r in status.status(self.home)}
        self.assertEqual([n for n, r in rows.items() if r.state == "missing"], ["data"])

        import repo
        data = self.home / "data"
        (data / "lca").mkdir(parents=True)
        (data / "oflc").mkdir()
        (data / "lca" / "LCA.xlsx").write_bytes(b"")
        (data / "oflc" / "ALC_Export.csv").write_text("x", encoding="utf-8")
        (data / "oflc" / "Geography.csv").write_text("x", encoding="utf-8")
        soc = person.load().default_soc
        repo.Repo(self.home / "tracker.db").replace_wages([soc], [("1", "Area", soc, 1, 2, 3, 4)])
        code, out = run("--status")
        self.assertEqual(code, 0, out)
        rows = {r.section: r for r in status.status(self.home)}
        self.assertEqual(rows["data"].state, "done")
        self.assertEqual(rows["links"].state, "optional")
        first = out.splitlines()[0]
        self.assertTrue(first.startswith("about    done     "), first)

    def test_unapproved_forms_missing(self):
        path = answers_copy("corporate", self.home, forms={"standard": {"workAuthorization": True,
                            "sponsorshipNeeded": True, "visaType": "OPT", "willingToRelocate": True},
                            "custom": [], "approved": False, "outbound": "ask"})
        self.assertEqual(run(path)[0], 0)
        rows = {r.section: r for r in status.status(self.home)}
        self.assertEqual(rows["forms"].state, "missing")
        self.assertEqual(run("--status")[0], 2)


if __name__ == "__main__":
    unittest.main()
