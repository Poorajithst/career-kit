"""The `automation` settings: load/validate in engine/automation.py, and setup step 9 through setup_write."""
import contextlib
import io
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _root import ROOT  # noqa: E402,F401
from _setup import answers_copy, fresh_home, use_home  # noqa: E402

import automation  # noqa: E402
import setup_write  # noqa: E402
from kitsetup import status  # noqa: E402

GOOD = {"auto_submit": False, "daily_cap": 5, "password_manager": "browser"}


def write_settings(directory: Path, data) -> Path:
    path = directory / "settings.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return path


class LoadTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="automation "))
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)

    def test_missing_file_is_off_with_defaults(self):
        a = automation.load(self.dir / "settings.yaml")
        self.assertEqual((a.auto_submit, a.daily_cap, a.password_manager, a.problem), (False, 5, "none", None))

    def test_no_automation_key_is_defaults(self):
        a = automation.load(write_settings(self.dir, {"route": "x"}))
        self.assertEqual(a, automation.Automation(False, 5, "none"))

    def test_valid_section(self):
        p = write_settings(self.dir, {"automation": {"auto_submit": True, "daily_cap": 3,
                                                     "password_manager": "bitwarden"}})
        self.assertEqual(automation.load(p), automation.Automation(True, 3, "bitwarden"))

    def test_bad_cap_turns_auto_off_and_names_it(self):
        p = write_settings(self.dir, {"automation": {"auto_submit": True, "daily_cap": "five"}})
        a = automation.load(p)
        self.assertFalse(a.auto_submit)
        self.assertEqual((a.daily_cap, a.password_manager), (5, "none"))
        self.assertIn("automation.daily_cap", a.problem)

    def test_unknown_key_turns_auto_off(self):
        p = write_settings(self.dir, {"automation": {"auto_submit": True, "cap": 3}})
        a = automation.load(p)
        self.assertFalse(a.auto_submit)
        self.assertIn("automation.cap: unknown key", a.problem)

    def test_unreadable_file_never_raises(self):
        p = self.dir / "settings.yaml"
        p.write_bytes(b"automation: [unclosed\n\xff")
        self.assertEqual(automation.load(p), automation.Automation(False, 5, "none"))

    def test_non_mapping_section_is_a_problem(self):
        a = automation.load(write_settings(self.dir, {"automation": "on"}))
        self.assertFalse(a.auto_submit)
        self.assertIn("automation", a.problem)


class ValidateTests(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(automation.validate(GOOD), [])

    def test_cap_bounds(self):
        for cap, ok in ((0, False), (11, False), (1, True), (10, True), (True, False), (2.5, False)):
            with self.subTest(cap=cap):
                got = automation.validate({**GOOD, "daily_cap": cap})
                self.assertEqual(got == [], ok, got)
                if not ok:
                    self.assertTrue(got[0].startswith("automation.daily_cap: "))

    def test_password_manager_enum(self):
        got = automation.validate({**GOOD, "password_manager": "keepass"})
        self.assertEqual(len(got), 1)
        self.assertTrue(got[0].startswith("automation.password_manager: must be one of: browser, 1password, "), got)

    def test_auto_submit_must_be_bool(self):
        got = automation.validate({**GOOD, "auto_submit": "yes"})
        self.assertTrue(got[0].startswith("automation.auto_submit: "), got)

    def test_where_prefix(self):
        self.assertTrue(automation.validate({"bogus": 1}, "x")[0].startswith("x.bogus: unknown key"))

    def test_auto_submit_required(self):
        self.assertTrue(automation.validate({"daily_cap": 5})[0].startswith("automation.auto_submit"))


def run(*argv) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = setup_write.main([str(a) for a in argv])
    return code, out.getvalue()


def settings_of(home: Path) -> dict:
    return yaml.safe_load((home / "settings.yaml").read_text(encoding="utf-8"))


def row(home: Path) -> status.Row:
    return {r.section: r for r in status.status(home)}["automation"]


class SetupSectionTests(unittest.TestCase):
    def setUp(self):
        self.home = fresh_home()
        use_home(self, self.home)

    def prepare(self, section) -> Path:
        path = answers_copy("corporate", self.home, automation=section)
        self.assertEqual(run(path, "--section", "visa", "--section", "targets")[0], 0)
        return path

    def test_writes_automation_and_keeps_other_settings(self):
        path = self.prepare(GOOD)
        before = settings_of(self.home)
        code, out = run(path, "--section", "automation")
        self.assertEqual(code, 0, out)
        after = settings_of(self.home)
        self.assertEqual(after["automation"], GOOD)
        self.assertEqual({k: v for k, v in after.items() if k != "automation"}, before)
        self.assertIn("route", after)

    def test_cap_defaults_to_five(self):
        path = self.prepare({"auto_submit": False, "password_manager": "none"})
        self.assertEqual(run(path, "--section", "automation")[0], 0)
        self.assertEqual(settings_of(self.home)["automation"]["daily_cap"], 5)

    def test_problem_writes_nothing(self):
        path = self.prepare({**GOOD, "daily_cap": 0})
        before = (self.home / "settings.yaml").read_bytes()
        code, out = run(path, "--section", "automation")
        self.assertEqual(code, 1, out)
        self.assertIn("automation.daily_cap", out)
        self.assertEqual((self.home / "settings.yaml").read_bytes(), before)

    def test_non_mapping_writes_nothing(self):
        path = self.prepare("yes")
        code, out = run(path, "--section", "automation")
        self.assertEqual(code, 1, out)
        self.assertIn("automation", out)

    def test_status_row(self):
        self.home.mkdir(parents=True)
        self.assertEqual((row(self.home).state, row(self.home).detail),
                         ("missing", "run /setup automation"))
        cases = [
            ({"auto_submit": False, "daily_cap": 5, "password_manager": "browser"},
             ("done", "auto-submit off; logins: browser")),
            ({"auto_submit": True, "daily_cap": 5, "password_manager": "bitwarden"},
             ("done", "auto-submit on, cap 5 a day; logins: bitwarden")),
        ]
        for section, expect in cases:
            with self.subTest(section=section):
                write_settings(self.home, {"automation": section})
                got = row(self.home)
                self.assertEqual((got.state, got.detail), expect)
        write_settings(self.home, {"automation": {"auto_submit": True, "daily_cap": "five"}})
        got = row(self.home)
        self.assertEqual(got.state, "missing")
        self.assertTrue(got.detail.endswith(": run /setup automation"), got.detail)
        self.assertIn("automation.daily_cap", got.detail)
        self.assertFalse((self.home / "tracker.db").exists())


if __name__ == "__main__":
    unittest.main()
