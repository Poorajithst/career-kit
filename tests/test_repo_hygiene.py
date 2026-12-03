import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _root import ROOT  # noqa: E402


class RepoHygieneTest(unittest.TestCase):
    def test_gitignore_covers_personal_files(self):
        lines = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        for pattern in ("/me/", "*.db", "*.db-*", "*.pdf", "*.docx", ".api_token", ".autofill_token"):
            self.assertIn(pattern, lines)


if __name__ == "__main__":
    unittest.main()
