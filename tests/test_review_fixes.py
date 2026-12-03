"""Final-review findings, each reproduced before its fix: bad settings, zero targets, unsynced tracks, a missing
sources.yaml, and owner-specific copy on the playbook page and in the sweep defaults."""
import datetime as dt
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _root import ENGINE  # noqa: E402
from _persona import FIXTURES, persona_home  # noqa: E402

import paths  # noqa: E402
import person  # noqa: E402
import repo  # noqa: E402
from web import create_app  # noqa: E402

BASE = "http://127.0.0.1:5057"


class HomeCase(unittest.TestCase):
    def setUp(self):
        self.home = persona_home()
        self.env = mock.patch.dict(os.environ, {"KIT_HOME": str(self.home)})
        self.env.start()
        self.repo = repo.Repo(paths.db())
        self.repo.init()
        self.repo.sync_tracks(person.load().tracks)

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.home.parent, ignore_errors=True)

    def settings(self, text):
        (self.home / "settings.yaml").write_text(text, encoding="utf-8")

    def client(self):
        return create_app(testing=True).test_client()


class BadSettingsTest(HomeCase):
    BAD = {"yaml": "owner: [unclosed\n", "list": "- just\n- a list\n",
           "tracks_dict": (FIXTURES / "persona" / "me" / "settings.yaml").read_text().replace(
               '  - {id: 1, name: "Data analytics"}', '  1: "Data analytics"').replace("tracks:\n", "tracks:\n", 1)}

    def test_load_raises_settings_error_naming_the_file(self):
        for name, text in self.BAD.items():
            with self.subTest(name=name):
                self.settings(text)
                with self.assertRaises(person.SettingsError) as cm:
                    person.load()
                self.assertIn("settings.yaml", str(cm.exception))

    def test_pages_and_api_name_the_file_not_500(self):
        self.settings(self.BAD["yaml"])
        c = self.client()
        for url in ("/overview", "/employers"):
            r = c.get(url, base_url=BASE)
            self.assertEqual(r.status_code, 503, url)
            self.assertIn("settings.yaml", r.get_data(as_text=True))

    def test_ct_init_names_the_file_without_traceback(self):
        self.settings(self.BAD["list"])
        env = {**os.environ, "KIT_HOME": str(self.home)}
        env.pop("CT_DB", None)
        done = subprocess.run([sys.executable, str(ENGINE / "ct.py"), "init"], env=env, capture_output=True, text=True)
        self.assertNotIn("Traceback", done.stderr)
        self.assertIn("settings.yaml", done.stdout + done.stderr)


class ZeroTargetsTest(HomeCase):
    def test_overview_renders_with_zero_targets(self):
        text = (self.home / "settings.yaml").read_text().replace("{applications: 6, outreach: 4}",
                                                                 "{applications: 0, outreach: 0}")
        self.settings(text)
        emp = self.repo.create("employers", {"name": "Co"})
        post = self.repo.create("postings", {"employer_id": emp["id"], "title": "Role"})
        self.repo.create("applications", {"posting_id": post["id"], "applied": dt.date.today().isoformat()})
        self.assertEqual(self.client().get("/overview", base_url=BASE).status_code, 200)


class TrackSyncTest(HomeCase):
    def test_track_added_in_settings_works_without_init(self):
        text = (self.home / "settings.yaml").read_text().replace(
            '  - {id: 1, name: "Data analytics"}', '  - {id: 1, name: "Data analytics"}\n  - {id: 2, name: "Data engineering"}')
        self.settings(text)
        c = self.client()
        self.assertEqual(c.get("/employers", base_url=BASE).status_code, 200)   # a page load syncs the tracks
        emp = self.repo.create("employers", {"name": "Co", "track": 2})
        self.assertEqual(emp["track"], 2)

    def test_unknown_track_message_names_track(self):
        with self.assertRaises(repo.ValidationError) as cm:
            self.repo.create("employers", {"name": "Co", "track": 99})
        msg = str(cm.exception)
        self.assertIn("track 99", msg)
        self.assertIn("settings.yaml", msg)


class MissingSourcesTest(HomeCase):
    def test_sweep_cli_names_sources_file(self):
        env = {**os.environ, "KIT_HOME": str(self.home)}
        env.pop("CT_DB", None)
        done = subprocess.run([sys.executable, str(ENGINE / "sweep.py"), "--dry-run"], env=env, capture_output=True,
                              text=True)
        self.assertNotIn("Traceback", done.stderr)
        self.assertIn("sources.yaml", done.stdout + done.stderr)
        self.assertIn("/setup", done.stdout + done.stderr)

    def test_sweep_action_names_sources_file(self):
        from web import actions
        with self.assertRaises(repo.ValidationError) as cm:
            actions.sweep_run(dry_run=True)
        self.assertIn("sources.yaml", str(cm.exception))


class GenericCopyTest(HomeCase):
    def test_playbook_page_is_generic(self):
        import playbook_page
        skill = FIXTURES / "skill"
        sections = [("loop", "The loop", skill / "SKILL.md"), ("missing", "Missing", skill / "references" / "nope.md")]
        with mock.patch.object(playbook_page, "SECTIONS", sections), mock.patch.object(playbook_page, "DB", paths.db()):
            playbook_page.build()
        page = (self.home / "playbook.html").read_text(encoding="utf-8")
        self.assertIn("<title>Career playbook</title>", page)
        self.assertIn(person.load().goal, page)

    def test_workday_queries_come_from_sources(self):
        import sweep
        seen = []
        with mock.patch.object(sweep, "http_json", lambda url, body=None: seen.append(body) or {"jobPostings": []}):
            list(sweep.fetch_workday({"host": "h", "tenant": "t", "site": "s"}))
        self.assertEqual([b["searchText"] for b in seen], [""])


if __name__ == "__main__":
    unittest.main()
