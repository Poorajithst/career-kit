#!/usr/bin/env python3
"""Tests for engine/deps.py and `ct.py doctor`. Everything is injected: no real Chrome or poppler lookup."""
import importlib
import os
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import _root  # noqa: E402,F401  (engine/ on sys.path)
import deps  # noqa: E402

MAC_CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
WIN_EDGE = "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe"


def which_only(*names):
    return lambda n: f"/usr/bin/{n}" if n in names else None


class FindChromeTest(unittest.TestCase):
    def test_env_override_wins(self):
        got = deps.find_chrome(env={"KIT_CHROME": "/opt/mine/chrome"}, platform="linux",
                               which=which_only("google-chrome"), is_file=lambda p: p == "/opt/mine/chrome")
        self.assertEqual(got, pathlib.Path("/opt/mine/chrome"))

    def test_env_override_not_a_file_falls_through(self):
        got = deps.find_chrome(env={"KIT_CHROME": "/nope"}, platform="linux",
                               which=which_only("chromium"), is_file=lambda p: False)
        self.assertEqual(got, pathlib.Path("/usr/bin/chromium"))

    def test_path_name_found(self):
        got = deps.find_chrome(env={}, platform="linux", which=which_only("msedge"), is_file=lambda p: False)
        self.assertEqual(got, pathlib.Path("/usr/bin/msedge"))

    def test_mac_standard_path(self):
        got = deps.find_chrome(env={}, platform="darwin", which=lambda n: None, is_file=lambda p: p == MAC_CHROME)
        self.assertEqual(got, pathlib.Path(MAC_CHROME))

    def test_mac_user_applications_folder(self):
        home = pathlib.PurePosixPath("/Users/example")
        user_edge = "/Users/example/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"
        got = deps.find_chrome(env={}, platform="darwin", which=lambda n: None, is_file=lambda p: p == user_edge,
                               home=home)
        self.assertEqual(got, pathlib.Path(user_edge))
        both = deps.find_chrome(env={}, platform="darwin", which=lambda n: None,
                                is_file=lambda p: p in (user_edge, MAC_CHROME), home=home)
        self.assertEqual(both, pathlib.Path(MAC_CHROME))  # the system-wide install comes first
        with mock.patch.object(pathlib.Path, "home", return_value=pathlib.PurePosixPath("/Users/example")):
            self.assertEqual(deps.find_chrome(env={}, platform="darwin", which=lambda n: None,
                                              is_file=lambda p: p == user_edge), pathlib.Path(user_edge))
        self.assertIsNone(deps.find_chrome(env={}, platform="linux", which=lambda n: None,
                                           is_file=lambda p: p == user_edge, home=home))

    def test_windows_standard_paths(self):
        got = deps.find_chrome(env={"PROGRAMFILES(X86)": "C:\\Program Files (x86)"}, platform="win32",
                               which=lambda n: None, is_file=lambda p: p == WIN_EDGE)
        self.assertEqual(got, pathlib.Path(WIN_EDGE))
        none = deps.find_chrome(env={}, platform="win32", which=lambda n: None, is_file=lambda p: True)
        self.assertIsNone(none)

    def test_nothing_found(self):
        self.assertIsNone(deps.find_chrome(env={}, platform="linux", which=lambda n: None, is_file=lambda p: False))


class CheckTest(unittest.TestCase):
    def run_check(self, platform="linux", version=(3, 12), which=None, find_module=None, env=None):
        return {c.name: c for c in deps.check(
            env=env or {}, platform=platform,
            which=which or (lambda n: None if n in ("pdfinfo", "pdftotext") else f"/usr/bin/{n}"),
            is_file=lambda p: False, find_module=find_module or (lambda m: object()), version=version)}

    def test_check_names_os_fix(self):
        rows = self.run_check(which=lambda n: None if n == "pdfinfo" else f"/usr/bin/{n}")
        self.assertFalse(rows["pdfinfo"].ok)
        self.assertTrue(rows["pdftotext"].ok)
        self.assertIn("apt", rows["pdfinfo"].fix)
        self.assertIn("brew", self.run_check(platform="darwin")["pdfinfo"].fix)
        self.assertIn("PATH", self.run_check(platform="win32")["pdfinfo"].fix)
        self.assertFalse(self.run_check(version=(3, 10))["python"].ok)
        self.assertTrue(self.run_check(version=(3, 11))["python"].ok)

    def test_modules_and_chrome_rows(self):
        rows = self.run_check(find_module=lambda m: None if m == "flask" else object(), which=lambda n: None)
        for m in ("yaml", "jinja2", "docx", "markdown", "openpyxl"):
            self.assertTrue(rows[m].ok)
        self.assertFalse(rows["flask"].ok)
        self.assertIn("pip install pyyaml jinja2 flask python-docx markdown openpyxl", rows["flask"].fix)
        self.assertFalse(rows["chrome"].ok)
        self.assertIn("KIT_CHROME", rows["chrome"].fix)


class DoctorTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["CT_DB"] = str(pathlib.Path(self.tmp.name) / "missing.db")
        import ct
        self.ct = importlib.reload(ct)

    def tearDown(self):
        os.environ.pop("CT_DB", None)
        self.tmp.cleanup()

    def test_ct_doctor_runs_without_db(self):
        rows = [deps.Check("python", True, "3.12", ""), deps.Check("chrome", True, "/x/chrome", "")]
        with mock.patch.object(deps, "check", return_value=rows):
            out = self.ct.main(["doctor"])
        self.assertEqual(out.splitlines()[0], "ok       python  3.12")
        self.assertFalse(pathlib.Path(os.environ["CT_DB"]).exists())

    def test_ct_doctor_exit_on_missing(self):
        rows = [deps.Check("python", True, "3.12", ""), deps.Check("pdfinfo", False, "not on PATH", "brew install poppler")]
        with mock.patch.object(deps, "check", return_value=rows):
            with self.assertRaises(SystemExit) as cm:
                self.ct.main(["doctor"])
        msg = str(cm.exception.code)
        self.assertIn("MISSING  pdfinfo  not on PATH  fix: brew install poppler", msg)


if __name__ == "__main__":
    unittest.main()
