"""setup_write.py: the visa and targets sections, and the runway milestones."""
import contextlib
import datetime as dt
import io
import sqlite3
import sys
import unittest
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _root import ROOT  # noqa: E402,F401
from _setup import answers_copy, fixture_answers, fresh_home, use_home  # noqa: E402

import paths  # noqa: E402
import person  # noqa: E402
import setup_write  # noqa: E402
from kitsetup import settings  # noqa: E402

D = dt.date
FULL = ("--section", "about", "--section", "contact", "--section", "links", "--section", "visa",
        "--section", "targets", "--section", "forms")


def run(*argv) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = setup_write.main([str(a) for a in argv])
    return code, out.getvalue()


def load(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


class MilestonesTest(unittest.TestCase):
    def test_milestones_cap_subject(self):
        ms, warnings = settings.milestones_for(D(2030, 12, 10), "cap_subject", False, D(2032, 5, 31), "F-1 STEM OPT")
        self.assertEqual([m["label"] for m in ms], ["Search starts", "Search check-in", "H-1B registration",
                                                    "Second registration", "Work authorization ends"])
        self.assertEqual([m["date"] for m in ms], [D(2030, 12, 10), D(2031, 2, 4), D(2031, 3, 1), D(2032, 3, 1),
                                                   D(2032, 5, 31)])
        self.assertEqual([m["kind"] for m in ms], ["start", "gate", "registration", "later", "gate"])
        self.assertEqual(ms[1]["note"], "keep going or change course")
        self.assertEqual(ms[4]["note"], "F-1 STEM OPT ends")
        self.assertEqual(warnings, [])

    def test_authorization_before_registration_warns(self):
        ms, warnings = settings.milestones_for(D(2030, 12, 10), "cap_subject", False, D(2031, 1, 15), "OPT")
        self.assertNotIn("Second registration", [m["label"] for m in ms])
        self.assertEqual(len(warnings), 1)
        self.assertIn("2031-01-15", warnings[0])
        self.assertIn("DSO", warnings[0])

    def test_cap_exempt_and_cap_counted_no_lottery(self):
        ms, warnings = settings.milestones_for(D(2030, 12, 10), "cap_exempt", False, None, "OPT")
        self.assertEqual([m["label"] for m in ms], ["Search starts", "Search check-in"])
        self.assertEqual(warnings, [])
        ms, warnings = settings.milestones_for(D(2030, 12, 10), "both", True, None, "OPT")
        self.assertEqual(len(ms), 2)
        self.assertEqual(len(warnings), 1)
        self.assertIn("Already counted against the H-1B cap", warnings[0])

    def test_registration_on_march_first_start(self):
        ms, _ = settings.milestones_for(D(2031, 3, 1), "cap_subject", False, None, "OPT")
        reg = [m for m in ms if m["kind"] == "registration"]
        self.assertEqual(reg[0]["date"], D(2032, 3, 1))
        self.assertEqual([m["kind"] for m in ms if m["kind"] == "later"], ["later"])

    def test_default_goal(self):
        self.assertEqual(settings.default_goal("cap_subject", D(2031, 3, 1), "corporate"),
                         "H-1B registration in 2031 with a sponsoring corporate employer.")
        self.assertEqual(settings.default_goal("cap_exempt", D(2031, 3, 1), "academia"),
                         "An H-1B with a cap-exempt academia employer.")
        self.assertEqual(settings.default_goal("both", D(2031, 3, 1), "research"),
                         "H-1B registration in 2031, or a cap-exempt research employer.")
        self.assertEqual(settings.default_goal("both", None, "research"),
                         "H-1B registration, or a cap-exempt research employer.")

    def test_default_goal_cap_counted_skips_the_registration(self):
        counted = ("An H-1B petition from a new sponsoring {} employer, without the registration (already counted "
                   "against the cap; confirm with an immigration attorney).")
        for route in ("cap_subject", "both"):
            self.assertEqual(settings.default_goal(route, None, "research", cap_counted=True),
                             counted.format("research"))
        self.assertEqual(settings.default_goal("cap_exempt", None, "academia", cap_counted=True),
                         "An H-1B with a cap-exempt academia employer.")


class SetupSettingsTest(unittest.TestCase):
    def setUp(self):
        self.home = fresh_home()
        use_home(self, self.home)

    def full_run(self, **overrides):
        answers = answers_copy("corporate", self.home, **overrides)
        code, out = run(answers, *FULL)
        self.assertEqual(code, 0, out)
        return answers

    def test_visa_targets_full_settings(self):
        self.full_run()
        s = self.home / "settings.yaml"
        data = load(s)
        data["default_soc"] = "15-2051"  # the pack section writes this (Task 4)
        s.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
        p = person.load()
        self.assertEqual(p.route, "cap_subject")
        self.assertEqual(p.tracks, {1: "Data analytics"})
        self.assertEqual(p.weekly_target, {"applications": 6, "outreach": 4})
        self.assertEqual(p.search.pay_floor, 85000)
        self.assertEqual(p.search.sector, "corporate")
        self.assertEqual(p.outbound, "ask")
        self.assertEqual(p.pace_start, D(2030, 12, 10))
        self.assertEqual(p.goal, "H-1B registration in 2031 with a sponsoring corporate employer.")
        con = sqlite3.connect(paths.db())
        try:
            self.assertEqual(con.execute("SELECT id, name FROM tracks").fetchall(), [(1, "Data analytics")])
        finally:
            con.close()
        self.assertEqual(load(self.home / "sources.yaml")["sources"], [])

    def test_user_goal_wins_and_defaults(self):
        t = {**fixture_answers("corporate")["targets"], "goal": "Lead analytics", "weekly_target": None}
        t.pop("weekly_target")
        self.full_run(targets=t)
        data = load(self.home / "settings.yaml")
        self.assertEqual(data["goal"], "Lead analytics")
        self.assertEqual(data["weekly_target"], {"applications": 5, "outreach": 3})

    def test_visa_warning_printed(self):
        v = {**fixture_answers("corporate")["visa"], "authorization_end": D(2031, 1, 15)}
        answers = answers_copy("corporate", self.home, visa=v)
        code, out = run(answers, "--section", "visa")
        self.assertEqual(code, 0, out)
        self.assertIn("warning: Work authorization (F-1 STEM OPT) ends 2031-01-15", out)

    def test_targets_problems(self):
        t = {**fixture_answers("corporate")["targets"], "sector": "government", "tracks": [],
             "weekly_target": {"applications": -1, "outreach": 4},
             "sources": [{"employer": "X", "kind": "myspace"},
                         {"employer": "Y", "kind": "rss", "url": "file:///etc/passwd"}]}
        answers = answers_copy("corporate", self.home, targets=t)
        code, out = run(answers, "--section", "targets")
        self.assertEqual(code, 1)
        for prefix in ("targets.sector:", "targets.tracks:", "targets.weekly_target.applications:",
                       "targets.sources[0].kind:", "targets.sources[1].url:"):
            self.assertTrue(any(line.startswith(prefix) for line in out.splitlines()), (prefix, out))
        self.assertFalse(paths.db().exists())
        self.assertFalse((self.home / "settings.yaml").exists())

    def test_section_keeps_other_keys(self):
        answers = self.full_run()
        before = load(self.home / "settings.yaml")
        data = yaml.safe_load(answers.read_text(encoding="utf-8"))
        data["visa"]["route"] = "both"
        answers.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
        code, out = run(answers, "--section", "visa")
        self.assertEqual(code, 0, out)
        after = load(self.home / "settings.yaml")
        self.assertEqual(after["route"], "both")
        for key in ("owner", "tracks", "outbound"):
            self.assertEqual(after[key], before[key])
        backups = list((self.home / "setup" / "backups").glob("settings.yaml-*"))
        self.assertEqual(len(backups), 1)

    def test_cap_counted_written_and_goal_without_lottery(self):
        v = {**fixture_answers("corporate")["visa"], "cap_counted": True, "route": "both"}
        answers = self.full_run(visa=v)
        data = load(self.home / "settings.yaml")
        self.assertIs(data["cap_counted"], True)
        self.assertEqual(data["goal"], "An H-1B petition from a new sponsoring corporate employer, without the "
                                       "registration (already counted against the cap; confirm with an immigration "
                                       "attorney).")
        self.assertNotIn("registration", [m["kind"] for m in data["milestones"]])
        data = load(answers)
        data["visa"]["cap_counted"] = False
        answers.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
        code, out = run(answers, "--section", "visa")
        self.assertEqual(code, 0, out)
        self.assertIs(load(self.home / "settings.yaml")["cap_counted"], False)

    def test_visa_problems(self):
        v = {"status": "", "authorization_end": "next May", "cap_counted": "no", "route": "lottery"}
        answers = answers_copy("corporate", self.home, visa=v)
        code, out = run(answers, "--section", "visa")
        self.assertEqual(code, 1)
        for prefix in ("visa.status:", "visa.authorization_end:", "visa.cap_counted:", "visa.route:"):
            self.assertTrue(any(line.startswith(prefix) for line in out.splitlines()), (prefix, out))


if __name__ == "__main__":
    unittest.main()
