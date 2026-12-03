import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _root  # noqa: E402,F401
from _persona import persona_home  # noqa: E402

import paths  # noqa: E402
import person  # noqa: E402
import repo  # noqa: E402
from web import create_app  # noqa: E402

BASE = "http://127.0.0.1:5057"


def app_for(home: Path):
    with mock.patch.dict(os.environ, {"KIT_HOME": str(home)}):
        r = repo.Repo(paths.db())
        r.init()
        if paths.settings().is_file():
            r.sync_tracks(person.load().tracks)
        return create_app(testing=True)


class PersonWebTest(unittest.TestCase):
    def setUp(self):
        self.home = persona_home()
        self.client = app_for(self.home).test_client()

    def tearDown(self):
        shutil.rmtree(self.home.parent, ignore_errors=True)

    def get(self, path):
        resp = self.client.get(path, base_url=BASE)
        self.assertEqual(resp.status_code, 200, path)
        return resp.get_data(as_text=True)

    def test_overview_shows_owner_and_goal(self):
        html = self.get("/overview")
        self.assertIn("Jordan Example", html)
        self.assertIn("H-1B registration in 2031", html)

    def test_lottery_lens_hidden_once_counted_against_the_cap(self):
        path = self.home / "settings.yaml"
        path.write_text(path.read_text(encoding="utf-8").replace("route: cap_subject", "route: both"),
                        encoding="utf-8")
        self.assertIn("Lottery weight", self.get("/overview"))
        path.write_text(path.read_text(encoding="utf-8") + "cap_counted: true\n", encoding="utf-8")
        html = self.get("/overview")
        self.assertNotIn("Lottery weight", html)
        self.assertNotIn("lottery entries", html)

    def test_settings_shows_targets_from_settings(self):
        html = self.get("/settings")
        self.assertIn("Jordan Example", html)
        self.assertNotIn("campaign.py", html)

    def test_employers_use_persona_tracks(self):
        r = repo.Repo(self.home / "tracker.db")
        emp = r.create("employers", {"name": "Example Co", "track": 1})
        html = self.get(f"/employers/{emp['id']}")
        self.assertIn("Data analytics", html)


class MissingSettingsWebTest(unittest.TestCase):
    def test_page_names_settings_and_setup(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            client = app_for(home).test_client()
            resp = client.get("/overview", base_url=BASE)
            self.assertNotEqual(resp.status_code, 500)
            html = resp.get_data(as_text=True)
            self.assertIn("settings.yaml", html)
            self.assertIn("/setup", html)


if __name__ == "__main__":
    unittest.main()
