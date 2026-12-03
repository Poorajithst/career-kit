import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _root  # noqa: E402,F401

import ct  # noqa: E402
from build import lint  # noqa: E402
from pack import CustomLint  # noqa: E402

TEXT = "Led the audit.\nI helped the team.\nMRN 1234 removed."


class LintTest(unittest.TestCase):
    def test_builtins_by_line_then_rule_order(self):
        hits = lint.run(TEXT, ["filler", "first_person"], [])
        self.assertEqual([(h.rule, h.line_no) for h in hits], [("filler", 2), ("first_person", 2)])
        self.assertEqual(hits[0].line, "I helped the team.")

    def test_custom_lint(self):
        c = CustomLint("patient-identifiers", r"\bMRN\b", "no medical record numbers")
        hits = lint.run(TEXT, [], [c])
        self.assertEqual([(h.rule, h.line_no) for h in hits], [("patient-identifiers", 3)])

    def test_builtin_patterns_are_case_insensitive(self):
        self.assertEqual(len(lint.run("PASSIONATE about MY work", ["filler", "first_person"], [])), 2)
        self.assertEqual(lint.run("Led the audit.", ["filler", "first_person"], []), [])

    def test_ct_lint_command(self):
        tmp = Path(tempfile.mkdtemp(prefix="lint test "))
        self.addCleanup(shutil.rmtree, tmp, True)
        clean, dirty = tmp / "clean.txt", tmp / "dirty.txt"
        clean.write_text("Led the audit.\n", encoding="utf-8")
        dirty.write_text(TEXT, encoding="utf-8")
        self.assertEqual(ct.main(["lint", str(clean)]), "lint: none")
        with self.assertRaises(SystemExit) as cm:
            ct.main(["lint", str(dirty)])
        self.assertIn("filler:2:", str(cm.exception))



class FirstPersonTest(unittest.TestCase):
    def count(self, text):
        return len(lint.run(text, ["first_person"], []))

    def test_real_first_person_is_caught(self):
        for text in ("I led the audit", "Reduced cost; my team grew", "We built it", "Ran our clinic", "so did I and MY team"):
            self.assertEqual(self.count(text), 1, text)

    def test_roman_numerals_and_abbreviations_pass(self):
        for text in ("Level I Trauma Center", "Phase I/II oncology trials", "Type I diabetes", "Title I schools",
                     "Part I of the exam", "Staged care, i.e. rounds", "Contact my.name@example.com",
                     "Led Phase II trials", "level I unit"):
            self.assertEqual(self.count(text), 0, text)


if __name__ == "__main__":
    unittest.main()
