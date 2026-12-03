import datetime as dt
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _root  # noqa: E402,F401
from _persona import persona_home  # noqa: E402

import person  # noqa: E402


class PersonTest(unittest.TestCase):
    def setUp(self):
        self.home = persona_home()

    def tearDown(self):
        shutil.rmtree(self.home.parent, ignore_errors=True)

    def test_loads_persona(self):
        p = person.load(self.home / "settings.yaml")
        self.assertEqual(p.owner, "Jordan Example")
        self.assertEqual(p.route, "cap_subject")
        self.assertEqual(p.tracks, {1: "Data analytics"})
        self.assertEqual(p.default_soc, "15-2051")
        self.assertEqual(p.weekly_target, {"applications": 6, "outreach": 4})
        self.assertEqual(p.pace_start, dt.date(2030, 12, 10))
        self.assertEqual(p.milestones[2].kind, "registration")
        self.assertEqual(p.milestones[2].date, dt.date(2031, 2, 24))
        label, day, kind, note = p.milestones[0]  # unpacks like the old tuples
        self.assertEqual((label, kind), ("Search starts", "start"))

    def test_missing_file_names_it_and_setup(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(person.MissingSettings) as ctx:
                person.load(Path(tmp) / "settings.yaml")
        msg = str(ctx.exception)
        self.assertIn("settings.yaml", msg)
        self.assertIn("/setup", msg)

    def test_unknown_milestone_kind_rejected(self):
        path = self.home / "settings.yaml"
        path.write_text(path.read_text().replace("kind: gate", "kind: party"))
        with self.assertRaises(ValueError):
            person.load(path)

    def test_unknown_route_rejected(self):
        path = self.home / "settings.yaml"
        path.write_text(path.read_text().replace("route: cap_subject", "route: lottery"))
        with self.assertRaises(ValueError):
            person.load(path)

    def test_missing_key_rejected(self):
        path = self.home / "settings.yaml"
        path.write_text(path.read_text().replace("default_soc:", "other_soc:"))
        with self.assertRaises(ValueError) as ctx:
            person.load(path)
        self.assertIn("default_soc", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
