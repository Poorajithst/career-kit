"""setup_write.py: the mira section and its status row."""
import contextlib
import io
import sys
import unittest
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _root import ROOT  # noqa: E402,F401
from _setup import answers_copy, fixture_answers, fresh_home, use_home  # noqa: E402

import mira  # noqa: E402
import repo  # noqa: E402
import setup_write  # noqa: E402
from kitsetup import status  # noqa: E402

CHOICE = {"install": True, "browser": "chrome", "customize": "settings", "switches": {"skipEeo": True}}
TOKEN = "t" * 40


def run(*argv) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = setup_write.main([str(a) for a in argv])
    return code, out.getvalue()


def load_yaml(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def settings_of(home: Path) -> dict:
    return yaml.safe_load((home / "settings.yaml").read_text(encoding="utf-8"))


def connect(home: Path, token: str = TOKEN) -> None:
    """Write the token and record the tracker's own connection row for it."""
    (home / ".autofill_token").write_text(token, encoding="utf-8")
    repo.Repo(home / "tracker.db").record_extension_connected(mira.token_fingerprint(token))


def row(home: Path) -> status.Row:
    return {r.section: r for r in status.status(home)}["mira"]


class MiraSectionTest(unittest.TestCase):
    def setUp(self):
        self.home = fresh_home()
        use_home(self, self.home)

    def prepare(self, mira_section) -> Path:
        path = answers_copy("corporate", self.home, mira=mira_section)
        self.assertEqual(run(path, "--section", "visa", "--section", "targets")[0], 0)
        return path

    def test_writes_choice(self):
        path = self.prepare(CHOICE)
        before = settings_of(self.home)
        code, out = run(path, "--section", "mira")
        self.assertEqual(code, 0, out)
        after = settings_of(self.home)
        self.assertEqual(after["mira"], CHOICE)
        self.assertEqual({k: v for k, v in after.items() if k != "mira"}, before)
        self.assertIn("route", after)
        self.assertIn("tracks", after)
        backups = list((self.home / "setup" / "backups").glob("settings.yaml-*"))
        self.assertTrue(backups)
        self.assertTrue(all("mira" not in load_yaml(b) for b in backups))

    def test_switches_omitted_when_empty(self):
        path = self.prepare({"install": True, "browser": "edge", "customize": "no"})
        self.assertEqual(run(path, "--section", "mira")[0], 0)
        self.assertEqual(settings_of(self.home)["mira"], {"install": True, "browser": "edge", "customize": "no"})

    def test_declined(self):
        path = self.prepare({"install": False})
        self.assertEqual(run(path, "--section", "mira")[0], 0)
        self.assertEqual(settings_of(self.home)["mira"], {"install": False})
        got = row(self.home)
        self.assertEqual(got.state, "done")
        self.assertIn("/setup mira", got.detail)

    def test_bad_answers_write_nothing(self):
        edge = {"install": True, "browser": "edge"}
        cases = [
            ({"install": "yes"}, "mira.install"),
            ({"install": False, "browser": "chrome"}, "mira.browser: leave it out when install is false"),
            ({"install": True, "browser": "firefox", "customize": "no"}, "mira.browser"),
            ({**edge, "customize": "maybe"}, "mira.customize"),
            ({"install": True, "browser": "edge"}, "mira.customize"),
            ({**edge, "customize": "no", "switches": {"skipEeo": True}}, "mira.switches"),
            ({**edge, "customize": "settings", "switches": {"darkMode": True}}, "mira.switches.darkMode"),
            ({**edge, "customize": "settings", "switches": {"skipEeo": "yes"}}, "mira.switches.skipEeo"),
            ({**edge, "customize": "settings", "switches": {"overlayDismissMs": 5000}},
             "mira.switches.overlayDismissMs"),
            ({**edge, "customize": "settings", "switches": ["skipEeo"]}, "mira.switches"),
            ("yes", "mira"),
        ]
        self.prepare(CHOICE)
        for section, expect in cases:
            with self.subTest(section=section):
                path = self.home.parent / "answers" / "answers.yaml"
                data = yaml.safe_load(path.read_text(encoding="utf-8"))
                data["mira"] = section
                path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
                before = (self.home / "settings.yaml").read_bytes()
                code, out = run(path, "--section", "mira")
                self.assertEqual(code, 1, out)
                self.assertIn(expect, out)
                self.assertEqual((self.home / "settings.yaml").read_bytes(), before)

    def test_unknown_switch_names_known_keys(self):
        path = self.prepare({**CHOICE, "switches": {"darkMode": True}})
        code, out = run(path, "--section", "mira")
        self.assertEqual(code, 1, out)
        self.assertIn("skipEeo", out)

    def test_dismiss_values(self):
        for value in (4000, 8000, 15000, None):
            with self.subTest(value=value):
                home = fresh_home()
                use_home(self, home)
                path = answers_copy("corporate", home, mira={**CHOICE, "switches": {"overlayDismissMs": value}})
                self.assertEqual(run(path, "--section", "mira")[0], 0)
                self.assertEqual(settings_of(home)["mira"]["switches"], {"overlayDismissMs": value})


class MiraStatusTest(unittest.TestCase):
    def setUp(self):
        self.home = fresh_home()
        use_home(self, self.home)

    def test_status_row_needs_connection(self):
        path = answers_copy("corporate", self.home,
                            forms={**fixture_answers("corporate")["forms"], "approved": True})
        self.assertEqual(run(path)[0], 0)
        got = row(self.home)
        self.assertEqual((got.state, got.detail), ("missing", "run /setup mira"))
        code, out = run("--status")
        self.assertEqual(code, 2, out)
        self.assertRegex(out, r"mira\s+missing\s+run /setup mira")
        connect(self.home)
        got = row(self.home)
        self.assertEqual(got.state, "done")
        self.assertTrue(got.detail.startswith("connected "), got.detail)

    def test_rotated_token_does_not_count(self):
        path = answers_copy("corporate", self.home)
        self.assertEqual(run(path)[0], 0)
        connect(self.home)
        (self.home / ".autofill_token").write_text("n" * 40, encoding="utf-8")
        self.assertEqual(row(self.home).state, "missing")

    def test_no_section_is_missing(self):
        got = row(self.home)
        self.assertEqual((got.state, got.detail), ("missing", "run /setup mira"))

    def test_status_creates_nothing(self):
        self.home.mkdir(parents=True)
        (self.home / "settings.yaml").write_text(yaml.safe_dump({"mira": CHOICE}), encoding="utf-8")
        (self.home / ".autofill_token").write_text(TOKEN, encoding="utf-8")
        code, out = run("--status")
        self.assertEqual(code, 2, out)
        self.assertFalse((self.home / "tracker.db").exists())
        self.assertEqual(sorted(p.name for p in self.home.iterdir()), [".autofill_token", "settings.yaml"])


if __name__ == "__main__":
    unittest.main()
