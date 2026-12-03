import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _root  # noqa: E402,F401
from _persona import init_repo, persona_home  # noqa: E402

import paths  # noqa: E402
import person  # noqa: E402
import repo  # noqa: E402
from web import create_app, wagelens  # noqa: E402

BASE = "http://127.0.0.1:5057"
ROW = ("10180", "Abilene, TX", "15-2051", 62400, 83200, 104000, 124800)


class LensTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.repo = repo.Repo(d / "t.db", sent_dir=d / "sent")
        init_repo(self.repo)
        self.repo.replace_wages(["15-2051"], [ROW])

    def tearDown(self):
        self.tmp.cleanup()

    def line(self, levels, loc="Abilene, Texas, USA", aliases=None):
        return wagelens.wage_line(self.repo, loc, "15-2051", wagelens.Lens("15-2051", levels, aliases or {}))

    def test_levels_highest_first(self):
        wl = self.line(("II", "III", "IV"))
        self.assertEqual(wl["levels"], [("IV", 124800), ("III", 104000), ("II", 83200)])

    def test_entries_follow_lowest_level(self):
        posting = {"location": "Abilene, Texas, USA", "soc": "15-2051", "status": "found", "fit": 1, "notes": ""}
        for levels, n in ((("II", "III", "IV"), 2), (("III", "IV"), 3)):
            out = wagelens.annotate(self.repo, [posting], wagelens.Lens("15-2051", levels, {}))
            self.assertEqual(out[0]["entries"], n)

    def test_alias_from_pack(self):
        self.assertIsNone(self.line(("III", "IV"), "Tye, Texas, USA"))
        self.assertIn("Abilene", self.line(("III", "IV"), "Tye, Texas, USA", {("Tye", "TX"): "Abilene"})["area"])

    def test_blank_requested_level_is_none(self):
        self.repo.replace_wages(["15-2051"], [("10180", "Abilene, TX", "15-2051", None, 83200, 104000, 124800)])
        self.assertIsNone(self.line(("I", "II")))
        self.assertIsNotNone(self.line(("II",)))


class LensWebTest(unittest.TestCase):
    def make(self, name="persona", pack_text=None, drop_pack=False):
        self.home = persona_home(name)
        if drop_pack:
            (self.home / "pack.yaml").unlink()
        if pack_text is not None:
            (self.home / "pack.yaml").write_text(pack_text, encoding="utf-8")
        with mock.patch.dict(os.environ, {"KIT_HOME": str(self.home)}):
            self.repo = repo.Repo(paths.db())
            self.repo.init()
            self.repo.sync_tracks(person.load().tracks)
            self.repo.replace_wages(["15-2051"], [ROW])
            emp = self.repo.create("employers", {"name": "Example Co", "track": 1})
            self.pid = self.repo.create("postings", {"employer_id": emp["id"], "title": "Data Analyst",
                                                     "url": "https://x/1", "location": "Abilene, Texas, USA",
                                                     "soc": "15-2051"})["id"]
            return create_app(testing=True).test_client()

    def tearDown(self):
        shutil.rmtree(self.home.parent, ignore_errors=True)

    def test_no_pack_shows_all_levels(self):
        resp = self.make(drop_pack=True).get("/postings", base_url=BASE)
        self.assertEqual(resp.status_code, 200)
        self.assertIn("L1", resp.get_data(as_text=True))

    def test_invalid_pack_is_503_naming_pack_yaml(self):
        resp = self.make(pack_text="pack_version: 1\n").get("/postings", base_url=BASE)
        self.assertEqual(resp.status_code, 503)
        self.assertIn("pack.yaml", resp.get_data(as_text=True))

    def test_non_utf8_pack_is_503_not_500(self):
        client = self.make()
        (self.home / "pack.yaml").write_bytes("name: Caf\xe9\n".encode("latin-1"))
        resp = client.get("/postings", base_url=BASE)
        self.assertEqual(resp.status_code, 503)
        html = resp.get_data(as_text=True)
        self.assertIn("pack.yaml", html)
        self.assertIn("UTF-8", html)

    def test_sort_by_wage(self):
        client = self.make()
        with mock.patch.dict(os.environ, {"KIT_HOME": str(self.home)}):
            self.repo.replace_wages(["15-2051"], [ROW, ("20000", "Tye, TX", "15-2051", 1, 2, 3, 200000)])
            emp = self.repo.create("employers", {"name": "Other Co", "track": 1})
            self.repo.create("postings", {"employer_id": emp["id"], "title": "Tye Analyst", "url": "https://x/2",
                                          "location": "Tye, Texas, USA", "soc": "15-2051"})
        resp = client.get("/postings?sort=wage", base_url=BASE)
        html = resp.get_data(as_text=True)
        self.assertEqual(resp.status_code, 200)
        self.assertLess(html.index("Tye Analyst"), html.index("Data Analyst"))

    def test_posting_page_lists_target_levels_only(self):
        self.client = self.make()
        resp = self.client.get(f"/postings/{self.pid}", base_url=BASE)
        html = resp.get_data(as_text=True)
        self.assertEqual(resp.status_code, 200)
        for lv in ("IV", "III", "II"):
            self.assertIn(f"<dt>Level {lv}</dt>", html)
        self.assertNotIn("<dt>Level I</dt>", html)
        self.assertIn("L2 ≥", self.client.get("/postings", base_url=BASE).get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
