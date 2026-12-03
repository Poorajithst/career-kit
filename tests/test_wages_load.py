import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _root  # noqa: E402,F401
from _persona import FIXTURES  # noqa: E402

import ct  # noqa: E402
import pack  # noqa: E402
import repo  # noqa: E402
import wages_load  # noqa: E402

A = pack.load(FIXTURES / "persona" / "me" / "pack.yaml")
ALC = ("Area,SocCode,GeoLvl,Level1,Level2,Level3,Level4,Average\n"
       "10180,15-2051,MSA,30,40,50,60,45\n"
       "10180,29-1141,MSA,20,25,30,35,28\n"
       "10180,11-1021,MSA,40,50,60,70,55\n"
       "10420,15-2051,MSA,,,,,\n")
GEO = ("Area,AreaName,State\n10180,\"Abilene, TX\",TX\n10180,\"Abilene, TX\",TX\n10420,\"Akron, OH\",OH\n")


def write(folder, alc=ALC, geo=GEO):
    (Path(folder) / "ALC_Export.csv").write_text(alc, encoding="utf-8")
    (Path(folder) / "Geography.csv").write_text(geo, encoding="utf-8")


class ReadOflcTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_reads_only_pack_socs_and_converts_to_annual(self):
        write(self.folder)
        self.assertEqual(wages_load.read_oflc(self.folder, A.socs),
                         [("10180", "Abilene, TX", "15-2051", 62400, 83200, 104000, 124800)])

    def test_lowercase_headers(self):
        alc = ALC.replace("Area,SocCode", "area,soccode").replace("Level1,Level2,Level3,Level4", "level_1,level_2,level_3,level_4")
        write(self.folder, alc=alc)
        self.assertEqual(len(wages_load.read_oflc(self.folder, A.socs)), 1)

    def test_missing_column(self):
        write(self.folder, alc=ALC.replace("Level4", "Other"))
        with self.assertRaises(ValueError) as cm:
            wages_load.read_oflc(self.folder, A.socs)
        self.assertIn("Level4", str(cm.exception))
        self.assertIn("Other", str(cm.exception))

    def test_missing_files(self):
        with self.assertRaises(FileNotFoundError) as cm:
            wages_load.read_oflc(self.folder, A.socs)
        for name in ("ALC_Export.csv", "Geography.csv"):
            self.assertIn(name, str(cm.exception))


class ReplaceWagesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name)
        write(self.folder)
        self.repo = repo.Repo(self.folder / "t.db", sent_dir=self.folder / "sent")
        self.repo.init()

    def tearDown(self):
        self.tmp.cleanup()

    def test_replace_twice_keeps_one_row(self):
        rows = wages_load.read_oflc(self.folder, A.socs)
        self.assertEqual(self.repo.replace_wages(A.socs, rows), 1)
        self.assertEqual(self.repo.replace_wages(A.socs, rows), 1)
        self.assertEqual(len(self.repo.wage("15-2051")), 1)

    def test_reload_with_suffixed_soc_replaces_old_rows(self):
        self.repo.replace_wages(["15-2051"], wages_load.read_oflc(self.folder, A.socs))
        new = [("99999", "Other, TX", "15-2051", 1, 2, 3, 4)]
        self.repo.replace_wages(["15-2051.00"], new)
        self.assertEqual([r["area"] for r in self.repo.wage("15-2051")], ["99999"])

    def test_cli_wages_load(self):
        os.environ["CT_DB"] = str(self.folder / "c.db")
        try:
            import importlib
            importlib.reload(ct).init()
            old = os.environ.get("KIT_HOME")
            os.environ["KIT_HOME"] = str(FIXTURES / "persona" / "me")
            try:
                out = ct.main(["wages-load", str(self.folder)])
            finally:
                if old is None:
                    os.environ.pop("KIT_HOME")
                else:
                    os.environ["KIT_HOME"] = old
        finally:
            os.environ.pop("CT_DB", None)
        self.assertIn("loaded 1 areas for SOC 15-2051", out)


if __name__ == "__main__":
    unittest.main()
