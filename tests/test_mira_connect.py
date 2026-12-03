#!/usr/bin/env python3
"""Tests for Task 3 of the Mira kit: the tracker logs the extension's first scoped call, the autofill token is shown
only in a terminal, and the start-year range rolls with the current year. Temp KIT_HOME files only."""
import datetime as dt
import io
import pathlib
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import _root  # noqa: E402,F401  (engine/ on sys.path)
from test_autofill_api import ApiBase  # noqa: E402

import autofill  # noqa: E402
import mira  # noqa: E402
from web import security  # noqa: E402

PREFIX = "Mira connected to the tracker (token "


class ConnectTest(ApiBase):
    def rows(self):
        return [e for e in self.repo.list("events") if e["actor"] == "extension"]

    def test_first_scoped_call_logs_once(self):
        for _ in range(2):
            self.assertEqual(self.api("GET", "/api/v1/profile", token=self.scoped).status_code, 200)
        rows = self.rows()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["kind"], "note")
        self.assertTrue(rows[0]["summary"].startswith(PREFIX))
        self.assertIn(mira.token_fingerprint(self.scoped), rows[0]["summary"])
        page = self.client.get("/log?days=1", base_url="http://127.0.0.1:5057").get_data(as_text=True)
        self.assertIn("Mira connected to the tracker", page)

    def test_api_token_does_not_count(self):
        self.api("GET", "/api/v1/profile")
        self.assertEqual(self.rows(), [])

    def test_rejected_token_does_not_count(self):
        self.assertEqual(self.api("GET", "/api/v1/profile", token="x" * 43).status_code, 401)
        self.assertEqual(self.rows(), [])

    def test_rotation_needs_new_connection(self):
        self.api("GET", "/api/v1/profile", token=self.scoped)
        old_fp = mira.token_fingerprint(self.scoped)
        self.assertIsNotNone(mira.connected_at(self.repo.db_path, old_fp))
        new = security.write_token(self.scoped_file)
        new_fp = mira.token_fingerprint(new)
        self.assertNotEqual(old_fp, new_fp)
        self.assertEqual(len(new_fp), 12)
        self.assertIsNone(mira.connected_at(self.repo.db_path, new_fp))
        self.api("GET", "/api/v1/profile", token=new)
        self.assertIsNotNone(mira.connected_at(self.repo.db_path, new_fp))
        self.assertEqual(len(self.rows()), 2)

    def test_record_failure_does_not_break_call(self):
        with mock.patch.object(type(self.repo), "record_extension_connected",
                               side_effect=sqlite3.OperationalError("database is locked")):
            self.assertEqual(self.api("GET", "/api/v1/profile", token=self.scoped).status_code, 200)

    def test_record_is_idempotent(self):
        self.assertTrue(self.repo.record_extension_connected("abc123abc123"))
        self.assertFalse(self.repo.record_extension_connected("abc123abc123"))


class MiraModuleTest(unittest.TestCase):
    def test_connected_at_creates_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            missing = pathlib.Path(d) / "nope.db"
            self.assertIsNone(mira.connected_at(missing, "x"))
            self.assertFalse(missing.exists())

    def test_read_token_short_or_missing(self):
        with tempfile.TemporaryDirectory() as d:
            f = pathlib.Path(d) / "t"
            self.assertIsNone(mira.read_token(f))
            f.write_text("short\n", encoding="utf-8")
            self.assertIsNone(mira.read_token(f))
            f.write_text("a" * 40 + "\n", encoding="utf-8")
            self.assertEqual(mira.read_token(f), "a" * 40)
            self.assertIsNone(mira.read_token(None))

    def test_module_is_flask_free(self):
        src = (HERE.parent / "engine" / "mira.py").read_text(encoding="utf-8")
        self.assertNotIn("flask", src.lower())
        imported = [line.split()[1] for line in src.splitlines() if line.startswith(("import ", "from "))]
        self.assertNotIn("web", imported)


class ShowTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = pathlib.Path(self.tmp.name)
        self.file = self.dir / ".autofill_token"
        self.profile = self.dir / "profile.yaml"
        self.profile.write_text("version: 1\n", encoding="utf-8")
        self.token = "t" * 43
        self.file.write_text(self.token + "\n", encoding="utf-8")
        self.file.chmod(0o600)

    def tearDown(self):
        self.tmp.cleanup()

    def run_main(self, argv, tty):
        import ct
        out = io.StringIO()
        out.isatty = lambda: tty
        with mock.patch.object(ct, "AUTOFILL_TOKEN_FILE", self.file), mock.patch.object(ct, "PROFILE", self.profile), \
                mock.patch.object(sys, "stdout", out):
            result = ct.main(argv)
        return result, out.getvalue()

    def test_show_refuses_without_terminal(self):
        err = io.StringIO()
        with mock.patch.object(sys, "stderr", err), self.assertRaises(SystemExit) as cm:
            self.run_main(["autofill-token", "--show"], tty=False)
        self.assertEqual(cm.exception.code, 2)
        self.assertIn("your own terminal", err.getvalue())
        self.assertNotIn(self.token, err.getvalue())

    def test_show_prints_token_in_terminal(self):
        result, printed = self.run_main(["autofill-token", "--show"], tty=True)
        self.assertEqual(result, self.token)       # main returns it; the entry point prints it once
        self.assertEqual(printed, "")

    def test_show_without_file_says_so(self):
        self.file.unlink()
        with self.assertRaises(SystemExit):
            self.run_main(["autofill-token", "--show"], tty=True)

    def test_no_cat_in_token_help(self):
        import ct
        with mock.patch.object(ct, "AUTOFILL_TOKEN_FILE", self.file), mock.patch.object(ct, "PROFILE", self.profile):
            kept = ct.autofill_token([])
            self.file.unlink()
            made = ct.autofill_token([])
        for text in (kept, made, ct.__doc__):
            self.assertNotIn("cat ", text)
        self.assertIn("autofill-token --show (in your own terminal)", kept)


class StartYearTest(unittest.TestCase):
    def test_start_year_rolls(self):
        self.assertEqual(autofill.start_year_range(dt.date(2031, 1, 5)), (2031, 2035))
        year = dt.date.today().year
        autofill.validate_standard({"earliestStartYear": year})
        with self.assertRaises(autofill.ValidationError) as cm:
            autofill.validate_standard({"earliestStartYear": year - 1})
        self.assertIn("earliestStartYear", str(cm.exception))
        self.assertNotIsInstance(autofill.STANDARD_KEYS["earliestStartYear"][1], tuple)

    def test_validation_uses_today(self):
        class Fake(dt.date):
            @classmethod
            def today(cls):
                return cls(2031, 1, 5)
        with mock.patch.object(autofill.dt, "date", Fake):
            autofill.validate_standard({"earliestStartYear": 2035})
            with self.assertRaises(autofill.ValidationError):
                autofill.validate_standard({"earliestStartYear": 2036})


if __name__ == "__main__":
    unittest.main()
