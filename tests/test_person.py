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

    def test_optional_outbound_and_search(self):
        path = self.home / "settings.yaml"
        p = person.load(path)
        self.assertEqual((p.outbound, p.search), ("ask", None))
        path.write_text(path.read_text() + "outbound: resume_only\nsearch:\n  sector: corporate\n"
                        "  locations: [Springfield, IL]\n  remote: true\n  pay_floor: 85000\n")
        p = person.load(path)
        self.assertEqual(p.outbound, "resume_only")
        self.assertEqual(p.search, person.Search("corporate", ("Springfield", "IL"), True, 85000))

    def test_optional_cap_counted(self):
        path = self.home / "settings.yaml"
        self.assertIs(person.load(path).cap_counted, False)
        path.write_text(path.read_text() + "cap_counted: true\n")
        self.assertIs(person.load(path).cap_counted, True)
        path.write_text(path.read_text().replace("cap_counted: true", "cap_counted: maybe"))
        with self.assertRaises(person.SettingsError) as ctx:
            person.load(path)
        self.assertIn("cap_counted", str(ctx.exception))

    def test_bad_outbound_named(self):
        path = self.home / "settings.yaml"
        path.write_text(path.read_text() + "outbound: always\n")
        with self.assertRaises(person.SettingsError) as ctx:
            person.load(path)
        self.assertIn("outbound", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
