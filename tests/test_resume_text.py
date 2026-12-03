"""resume_text.text_of and `ct.py resume-text`."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _root  # noqa: E402,F401
from _persona import FIXTURES  # noqa: E402

import deps  # noqa: E402
import resume_text  # noqa: E402


class ResumeTextTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="kit resume "))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def test_docx_paragraphs_and_tables(self):
        import docx
        d = docx.Document()
        d.add_paragraph("Alpha line")
        t = d.add_table(rows=1, cols=2)
        t.cell(0, 0).text = "Cell one"
        t.cell(0, 1).text = "Cell two"
        d.add_paragraph("Omega line")
        path = self.tmp / "r.docx"
        d.save(path)
        text = resume_text.text_of(path)
        pos = [text.index(s) for s in ("Alpha line", "Cell one", "Cell two", "Omega line")]
        self.assertEqual(pos, sorted(pos))

    def test_txt_and_unknown(self):
        p = self.tmp / "r.txt"
        p.write_text("José Núñez\nLine two", encoding="utf-8")
        self.assertEqual(resume_text.text_of(p), "José Núñez\nLine two")
        bad = self.tmp / "r.rtf"
        bad.write_text("x", encoding="utf-8")
        with self.assertRaises(ValueError) as cm:
            resume_text.text_of(bad)
        self.assertIn("r.rtf: send a PDF, DOCX or text file", str(cm.exception))

    def test_pdf_without_pdftotext_names_doctor(self):
        p = self.tmp / "r.pdf"
        p.write_bytes(b"%PDF-1.4")
        with mock.patch.object(shutil, "which", return_value=None):
            with self.assertRaises(RuntimeError) as cm:
                resume_text.text_of(p)
        self.assertIn("python3 engine/ct.py doctor", str(cm.exception))

    def test_ct_resume_text_errors_exit(self):
        import ct
        bad = self.tmp / "r.rtf"
        bad.write_text("x", encoding="utf-8")
        with self.assertRaises(SystemExit) as cm:
            ct.main(["resume-text", str(bad)])
        self.assertIn("send a PDF, DOCX or text file", str(cm.exception.code))
        p = self.tmp / "r.txt"
        p.write_text("hello", encoding="utf-8")
        self.assertEqual(ct.main(["resume-text", str(p)]), "hello")

    @unittest.skipUnless(shutil.which("pdftotext") and deps.find_chrome(), "needs pdftotext and Chrome")
    def test_pdf(self):
        import yaml
        import pack
        from build import build
        A = FIXTURES / "persona" / "me"
        data = yaml.safe_load((A / "content" / "master.yaml").read_text(encoding="utf-8"))
        html = build.render_html(data, pack.load(A / "pack.yaml").resume)
        h = self.tmp / "r.html"
        h.write_text(html, encoding="utf-8")
        pdf = self.tmp / "r.pdf"
        build.chrome_pdf(h, pdf)
        self.assertIn("Jordan Example", resume_text.text_of(pdf))


if __name__ == "__main__":
    unittest.main()
