"""The CLIs print UTF-8 even when the console or pipe uses a narrow code page (Windows: cp1252), so text with
characters such as a check mark, an arrow or "at least" never stops a command with UnicodeEncodeError."""
import datetime as dt
import os
import subprocess
import sys
import unittest
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _root import ENGINE  # noqa: E402
from _setup import fresh_home, use_home  # noqa: E402

TEXT = "Shipped ✓ dashboards → teams ≥ 3"


def run(script: str, *args: str, home: Path | None = None) -> subprocess.CompletedProcess:
    env = {**os.environ, "PYTHONIOENCODING": "cp1252"}
    if home is not None:
        env["KIT_HOME"] = str(home)
    return subprocess.run([sys.executable, str(ENGINE / script), *args], env=env, capture_output=True)


class Utf8OutputTest(unittest.TestCase):
    def setUp(self):
        self.home = fresh_home()
        use_home(self, self.home)
        self.home.parent.mkdir(parents=True, exist_ok=True)

    def test_ct_resume_text_prints_utf8_on_a_cp1252_pipe(self):
        resume = self.home.parent / "resume.txt"
        resume.write_text(TEXT + "\n", encoding="utf-8")
        done = run("ct.py", "resume-text", str(resume), home=self.home)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        self.assertIn(TEXT, done.stdout.decode("utf-8"))

    def test_ct_error_message_prints_utf8_on_a_cp1252_pipe(self):
        done = run("ct.py", "resume-text", str(self.home.parent / f"{TEXT}.txt"), home=self.home)
        self.assertNotEqual(done.returncode, 0)
        err = done.stderr.decode("utf-8")
        self.assertIn(TEXT, err)
        self.assertNotIn("UnicodeEncodeError", err)

    def test_setup_write_prints_utf8_on_a_cp1252_pipe(self):
        answers = self.home.parent / "answers.yaml"
        visa = {"status": TEXT, "authorization_end": dt.date(2031, 1, 15), "cap_counted": False,
                "route": "cap_subject", "start": dt.date(2030, 12, 10)}
        answers.write_text(yaml.safe_dump({"answers_version": 1, "visa": visa}, allow_unicode=True),
                           encoding="utf-8")
        done = run("setup_write.py", str(answers), "--section", "visa", "--dry-run", home=self.home)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        self.assertIn(f"warning: Work authorization ({TEXT})", done.stdout.decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
