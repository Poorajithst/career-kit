import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _root  # noqa: E402,F401
from _persona import FIXTURES  # noqa: E402

import pack  # noqa: E402
import yaml  # noqa: E402
from build import build  # noqa: E402

A, B = FIXTURES / "persona" / "me", FIXTURES / "persona_b" / "me"


def master(p):
    return yaml.safe_load((p / "content" / "master.yaml").read_text(encoding="utf-8"))


def rules(p):
    return pack.load(p).resume


CV = FIXTURES / "cv" / "master.yaml"
CV_PACK = FIXTURES / "packs" / "academia_cv.yaml"


def cv_data():
    return yaml.safe_load(CV.read_text(encoding="utf-8"))


def h2s(html):
    return re.findall(r"<h2>(.*?)</h2>", html)


class SectionsTest(unittest.TestCase):
    def test_persona_a_sections(self):
        keys = [k for k, _, _ in build.sections(master(A), rules(A / "pack.yaml"))]
        self.assertEqual(keys, ["summary", "experience", "skills", "education"])

    def test_persona_b_licenses_after_education(self):
        out = build.sections(master(B), rules(B / "pack.yaml"))
        self.assertEqual([k for k, _, _ in out], ["summary", "experience", "education", "licenses"])
        self.assertEqual(out[-1][1], "Licenses")

    def test_required_section_empty_raises(self):
        data = master(B)
        del data["licenses"]
        with self.assertRaises(ValueError) as cm:
            build.sections(data, rules(B / "pack.yaml"))
        self.assertIn("licenses", str(cm.exception))

    def test_heading_override(self):
        r = rules(A / "pack.yaml")
        r = pack.ResumeRules(**{**r.__dict__, "headings": {"skills": "Tools"}})
        heads = {k: h for k, h, _ in build.sections(master(A), r)}
        self.assertEqual(heads["skills"], "Tools")


class CvTest(unittest.TestCase):
    def setUp(self):
        self.rules = pack.load(CV_PACK).resume
        self.tmp = Path(tempfile.mkdtemp(prefix="cv test "))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_html_headings(self):
        self.assertEqual(h2s(build.render_html(cv_data(), self.rules)),
                         ["Education", "Research Experience", "Publications", "Grants and Funding",
                          "Teaching", "Presentations"])

    def test_docx_same_headings(self):
        from docx import Document
        path = self.tmp / "cv.docx"
        build.build_docx(cv_data(), self.rules, path)
        heads = [p.text for p in Document(str(path)).paragraphs
                 if p.text.isupper() and p.text.title() in
                 ("Education", "Research Experience", "Publications", "Grants And Funding", "Teaching",
                  "Presentations")]
        self.assertEqual([h.title().replace(" And ", " and ") for h in heads],
                         ["Education", "Research Experience", "Publications", "Grants and Funding",
                          "Teaching", "Presentations"])

    def test_year_items_render(self):
        html = build.render_html(cv_data(), self.rules)
        self.assertIn("Placeholder Ledgers and Imaginary Ports", html)
        self.assertIn("(2030)", html)

    def test_no_page_problem_without_cap(self):
        rep = build.evaluate("Casey Placeholder casey@example.net +1 555 555 0111 Example University, Example City",
                             9, cv_data(), self.rules)
        self.assertFalse([p for p in rep.problems if "limit" in p])


class EvaluateTest(unittest.TestCase):
    def setUp(self):
        self.data = master(A)
        self.rules = rules(A / "pack.yaml")
        self.text = "Jordan Example\njordan@example.com  +1 555 555 0100  Springfield, IL\nTableau\nAcme Analytics"

    def test_good_report(self):
        rep = build.evaluate(self.text, 2, self.data, self.rules)
        self.assertTrue(rep.ok, rep.lines())

    def test_over_page_limit(self):
        rep = build.evaluate(self.text, 3, self.data, self.rules)
        self.assertFalse(rep.ok)
        self.assertTrue(any("over the limit of 2" in p for p in rep.problems))

    def test_keywords_fall_back_to_pack(self):
        rep = build.evaluate(self.text, 2, self.data, self.rules)
        self.assertEqual(sorted(rep.keywords), ["Looker", "Tableau"])
        self.assertEqual(rep.missing, ["Looker"])

    def test_meta_keywords_win(self):
        data = {**self.data, "meta": {**self.data["meta"], "keywords": ["Excel"]}}
        rep = build.evaluate(self.text, 2, data, self.rules)
        self.assertEqual(list(rep.keywords), ["Excel"])

    def test_missing_phone(self):
        rep = build.evaluate("Jordan Example\njordan@example.com Springfield, IL", 2, self.data, self.rules)
        self.assertFalse(rep.contact_ok)
        self.assertFalse(rep.ok)

    def test_contact_whitespace_normalised(self):
        rep = build.evaluate("Jordan   Example\njordan@example.com\n+1 555\n555 0100 Springfield,  IL",
                             2, self.data, self.rules)
        self.assertTrue(rep.contact_ok)

    def test_persona_b_email_only_contact(self):
        rep = build.evaluate("Riley Sample riley@example.org Example Health", 1, master(B), rules(B / "pack.yaml"))
        self.assertTrue(rep.contact_ok)

    def test_missing_employer_is_a_problem(self):
        text = "Jordan Example\njordan@example.com  +1 555 555 0100  Springfield, IL\nTableau"
        rep = build.evaluate(text, 2, self.data, self.rules)
        self.assertIn("employer missing from the text: Acme Analytics", rep.problems)
        self.assertFalse(rep.ok)
        rep = build.evaluate(text + "\nAcme\n  Analytics", 2, self.data, self.rules)
        self.assertFalse([p for p in rep.problems if "employer missing" in p])

    def test_entry_without_employer_is_skipped(self):
        data = {**self.data, "experience": [{"title": "Volunteer"}]}
        rep = build.evaluate(self.text, 2, data, self.rules)
        self.assertFalse([p for p in rep.problems if "employer missing" in p])

    def test_lint_hits_fail_report(self):
        rep = build.evaluate(self.text + "\nI helped the team", 2, self.data, self.rules)
        self.assertFalse(rep.ok)
        self.assertTrue(rep.hits)
        self.assertTrue(any("filler:" in l for l in rep.lines()))

    def test_custom_lint_from_pack(self):
        rep = build.evaluate("Riley Sample riley@example.org\nExample Health\nMRN 55", 1, master(B), rules(B / "pack.yaml"))
        self.assertEqual([h.rule for h in rep.hits], ["patient-identifiers"])


if __name__ == "__main__":
    unittest.main()
