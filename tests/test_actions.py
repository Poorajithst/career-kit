#!/usr/bin/env python3
"""Tests for the action pages: Resumes (build, log the send), Sweep, and POST /api/v1/build and /api/v1/sweep.

Never runs the real build or the network: BUILD_RUNNER, SWEEP_FETCHERS and SWEEP_CONFIG are injected.

Run from career/:  python3 -m unittest discover -s tracker -p 'test_*.py'
"""
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import _root  # noqa: E402,F401  (engine/ on sys.path)
from _root import ENGINE  # noqa: E402

import repo  # noqa: E402
from test_pages import BASE, PageTest  # noqa: E402
from web import actions  # noqa: E402

REPORT = ("PDF: Stem_Resume.pdf\nPages: 2\nWords: 812\nContact extractable: True\n"
          "Keyword counts: {}\nMissing keywords: SQL, Tableau\n")


class FakeRun:
    """Stands in for subprocess.run: records the call, optionally writes the output files."""
    def __init__(self, stdout=REPORT, code=0, raises=None, files=(), out=None):
        self.stdout, self.code, self.raises, self.files, self.out, self.calls = stdout, code, raises, files, out, []

    def __call__(self, argv, **kw):
        self.calls.append((argv, kw))
        if self.raises:
            raise self.raises
        for f in self.files:
            (self.out / f).parent.mkdir(parents=True, exist_ok=True)
            (self.out / f).write_bytes(b"%PDF fake " + f.encode())
        return subprocess.CompletedProcess(argv, self.code, stdout=self.stdout, stderr="")


class ActionTest(PageTest):
    def setUp(self):
        super().setUp()
        d = pathlib.Path(self.tmp.name)
        self.career = d / "career"
        (self.career / "content" / "variants").mkdir(parents=True)
        (self.career / "content" / "master.yaml").write_text("meta:\n  file_stem: Stem_Resume\n")
        (self.career / "content" / "variants" / "corp.yaml").write_text("meta:\n  file_stem: Stem_Corp\n")
        self.out = self.career / "out"
        self.out.mkdir()
        self.app.config.update(CAREER_DIR=self.career, OUT_DIR=self.out)

    def fake(self, **kw):
        f = FakeRun(out=self.out, **kw)
        self.app.config["BUILD_RUNNER"] = f
        return f


class BuildTest(ActionTest):
    def test_variants_lists_master_then_stems(self):
        self.assertEqual(actions.variants(self.career), ["master", "corp"])

    def test_build_parses_report(self):
        f = self.fake(files=["Stem_Resume.pdf", "Stem_Resume.docx"])
        html = self.post("/resumes/build", {"variant": "master"}).get_data(as_text=True)
        argv, kw = f.calls[0]
        self.assertEqual(argv, [sys.executable, str(ENGINE / "build" / "build.py")])
        self.assertEqual(kw["cwd"], self.career)
        self.assertEqual(kw["timeout"], 120)
        self.assertFalse(kw.get("shell"))
        self.assertIn("Pages", html)
        self.assertIn("812", html)
        self.assertIn("SQL, Tableau", html)
        self.assertIn('href="/files/out/Stem_Resume.pdf"', html)
        self.assertIn('href="/files/out/Stem_Resume.docx"', html)

    def test_build_subfolders(self):
        """30 Nov 2026: build.py prints 'PDF: pdf/<stem>.pdf' and writes the DOCX to out/docx/."""
        self.fake(stdout=REPORT.replace("PDF: Stem_Resume.pdf", "PDF: pdf/Stem_Resume.pdf"),
                  files=["pdf/Stem_Resume.pdf", "docx/Stem_Resume.docx"])
        html = self.post("/resumes/build", {"variant": "master"}).get_data(as_text=True)
        self.assertIn('href="/files/out/pdf/Stem_Resume.pdf"', html)
        self.assertIn('href="/files/out/docx/Stem_Resume.docx"', html)

    def test_build_variant_argv(self):
        f = self.fake()
        self.post("/resumes/build", {"variant": "corp"})
        self.assertEqual(f.calls[0][0], [sys.executable, str(ENGINE / "build" / "build.py"), "--variant", "content/variants/corp.yaml"])

    def test_build_rejects_unknown_variant(self):
        f = self.fake()
        for bad in ("../x", "nope", ""):
            with self.assertRaises(repo.ValidationError):
                actions.build(bad, self.career, runner=f)
            r = self.post("/resumes/build", {"variant": bad})
            self.assertIn(r.status_code, (303, 400))
        self.assertEqual(f.calls, [])

    def test_build_timeout_message(self):
        self.fake(raises=subprocess.TimeoutExpired(["x"], 120))
        html = self.post("/resumes/build", {"variant": "master"}).get_data(as_text=True)
        self.assertIn("Build failed: Build timed out after 120 s", html)
        self.assertIn("Build", self.html("/resumes"))   # the page stays usable

    def test_build_nonzero_exit_shows_error(self):
        self.fake(stdout="Traceback: boom\n", code=1)
        html = self.post("/resumes/build", {"variant": "master"}).get_data(as_text=True)
        self.assertIn("Build failed:", html)
        self.assertIn("Traceback: boom", html)

    def test_build_check_failure_shows_problem_and_links_pdf(self):
        out = ("PDF: pdf/Stem_Resume.pdf\nPages: 3\nWords: 900\nContact extractable: True\n"
               "Keyword counts: {}\nMissing keywords: none\nLint: none\nProblem: Pages: 3 over the limit of 2\n")
        self.fake(stdout=out, code=1, files=("pdf/Stem_Resume.pdf", "docx/Stem_Resume.docx"))
        html = self.post("/resumes/build", {"variant": "master"}).get_data(as_text=True)
        self.assertIn("Built, but the checks failed: Pages: 3 over the limit of 2", html)
        self.assertNotIn("Build failed", html)
        self.assertIn("Stem_Resume.pdf", html)
        self.assertIn("Stem_Resume.docx", html)

    def test_build_error_only_shows_message_as_headline(self):
        self.fake(stdout="pack.yaml not found at /x. Run /setup pack.\n", code=1)
        html = self.post("/resumes/build", {"variant": "master"}).get_data(as_text=True)
        self.assertIn("Build failed: pack.yaml not found at /x. Run /setup pack.", html)
        self.assertNotIn("Built, but", html)

    def test_build_requires_csrf(self):
        self.fake()
        self.assertEqual(self.post("/resumes/build", {"variant": "master"}, csrf=False).status_code, 400)


class LogSendTest(ActionTest):
    def test_log_send_from_ui_creates_application(self):
        (self.out / "Stem_Resume.pdf").write_bytes(b"%PDF bytes")
        html = self.html("/resumes")
        self.assertIn("Data Analyst", html)        # found
        self.assertIn("Gov PM", html)              # ready
        r = self.post("/resumes/log-send", {"posting_id": self.p1["id"], "file": "Stem_Resume.pdf"})
        self.assertEqual(r.status_code, 303)
        apps = self.repo.list("applications", {"posting_id": self.p1["id"]})
        self.assertEqual(len(apps), 1)
        self.assertEqual(apps[0]["resume_file"], "Stem_Resume.pdf")
        self.assertEqual(self.repo.get("postings", self.p1["id"])["status"], "applied")
        self.assertEqual(len(list(self.repo.sent_dir.glob("*_Stem_Resume.pdf"))), 1)

    def test_log_send_from_pdf_subfolder(self):
        (self.out / "pdf").mkdir()
        (self.out / "pdf" / "Stem_Resume.pdf").write_bytes(b"%PDF bytes")
        self.assertIn("pdf/Stem_Resume.pdf", self.html("/resumes"))
        r = self.post("/resumes/log-send", {"posting_id": self.p1["id"], "file": "pdf/Stem_Resume.pdf"})
        self.assertEqual(r.status_code, 303)
        apps = self.repo.list("applications", {"posting_id": self.p1["id"]})
        self.assertEqual(apps[0]["resume_file"], "Stem_Resume.pdf")

    def test_log_send_rejects_other_subfolders(self):
        (self.out / "docx").mkdir()
        (self.out / "docx" / "Stem_Resume.pdf").write_bytes(b"%PDF bytes")
        self.post("/resumes/log-send", {"posting_id": self.p1["id"], "file": "docx/Stem_Resume.pdf"})
        self.assertEqual(self.repo.list("applications", {"posting_id": self.p1["id"]}), [])

    def test_log_send_rejects_unlisted_file(self):
        (self.out / "Stem_Resume.pdf").write_bytes(b"x")
        (self.out / "secret.txt").write_bytes(b"x")
        for bad in ("../x.pdf", "secret.txt", "missing.pdf", ""):
            self.post("/resumes/log-send", {"posting_id": self.p1["id"], "file": bad})
        self.assertEqual(self.repo.list("applications", {"posting_id": self.p1["id"]}), [])


class SweepTest(ActionTest):
    CFG = {"sources": [{"employer": "Fake Co", "kind": "fake"}], "min_relevance": 1}

    def setUp(self):
        super().setUp()
        hit = [("Data Analyst, Demand Forecasting", "https://jobs.example/sweep-1", "Austin, TX")]
        self.app.config.update(SWEEP_CONFIG=self.CFG, SWEEP_FETCHERS={"fake": lambda src: iter(hit)})

    def found(self):
        return self.repo.list("postings", {"url": "https://jobs.example/sweep-1"})

    def test_sweep_preview_adds_nothing(self):
        html = self.post("/sweep", {"mode": "preview"}).get_data(as_text=True)
        self.assertIn("Data Analyst, Demand Forecasting", html)
        self.assertIn("would add 1", html)
        self.assertEqual(self.found(), [])

    def test_sweep_add_inserts(self):
        html = self.post("/sweep", {"mode": "add"}).get_data(as_text=True)
        self.assertIn("added 1", html)
        self.assertEqual(len(self.found()), 1)

    def test_sweep_page_names_both_actions(self):
        html = self.html("/sweep")
        self.assertIn("Preview sweep", html)
        self.assertIn("Add new postings", html)

    def test_sweep_error_line_is_shown(self):
        self.app.config["SWEEP_FETCHERS"] = {"fake": lambda src: (_ for _ in ()).throw(RuntimeError("feed down"))}
        html = self.post("/sweep", {"mode": "preview"}).get_data(as_text=True)
        self.assertIn("feed down", html)


class SweepPackWebTest(ActionTest):
    def setUp(self):
        super().setUp()
        self.app.config.update(SWEEP_CONFIG=SweepTest.CFG, SWEEP_FETCHERS={"fake": lambda src: iter([])})
        self.home = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.home, True)

    def use_pack(self, text=None):
        path = self.home / "pack.yaml"
        if text is not None:
            path.write_text(text)
        self.app.config["PACK_PATH"] = path

    def test_invalid_pack_is_a_503_naming_pack_yaml(self):
        self.use_pack("name: x\n")
        r = self.post("/sweep", {"mode": "preview"})
        self.assertEqual(r.status_code, 503)
        html = r.get_data(as_text=True)
        self.assertIn("pack.yaml", html)
        self.assertIn("/setup pack", html)

    def test_bad_pack_page_says_setup_pack_once_and_keeps_line_breaks(self):
        self.use_pack("name: x\n")
        html = self.post("/sweep", {"mode": "preview"}).get_data(as_text=True)
        self.assertEqual(html.count("/setup pack"), 1)
        self.assertIn('class="lede multiline"', html)
        css = (pathlib.Path(__file__).resolve().parent.parent / "engine" / "web" / "static" / "pages.css").read_text()
        self.assertRegex(css, r"\.multiline\s*\{\s*white-space:\s*pre-line")

    def test_missing_pack_is_a_message_on_the_page(self):
        self.use_pack()
        r = self.post("/sweep", {"mode": "preview"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("pack.yaml not found", r.get_data(as_text=True))

    def test_api_missing_pack_is_a_400_not_a_500(self):
        self.use_pack()
        token = self.app.config["API_TOKEN"]
        r = self.client.post("/api/v1/sweep", json={"dry_run": True}, headers={"Authorization": f"Bearer {token}"},
                             base_url=BASE)
        self.assertEqual(r.status_code, 400)
        self.assertIn("pack.yaml", r.get_data(as_text=True))


class ApiActionTest(ActionTest):
    def setUp(self):
        super().setUp()
        self.token = self.app.config["API_TOKEN"]
        self.app.config.update(SWEEP_CONFIG=SweepTest.CFG, SWEEP_FETCHERS={"fake": lambda src: iter([])})

    def api(self, path, json=None, token=True):
        h = {"Authorization": f"Bearer {self.token}"} if token else {}
        return self.client.post(path, json=json, headers=h, base_url=BASE)

    def test_api_build_and_sweep_require_token(self):
        f = self.fake()
        self.assertEqual(self.api("/api/v1/build", {"variant": "master"}, token=False).status_code, 401)
        self.assertEqual(self.api("/api/v1/sweep", {"dry_run": True}, token=False).status_code, 401)
        self.assertEqual(f.calls, [])

    def test_api_build(self):
        self.fake()
        body = self.api("/api/v1/build", {"variant": "master"}).get_json()
        self.assertTrue(body["ok"])
        self.assertEqual((body["data"]["pages"], body["data"]["words"]), (2, 812))
        self.assertEqual(body["data"]["missing"], ["SQL", "Tableau"])
        r = self.api("/api/v1/build", {"variant": "../x"})
        self.assertEqual(r.status_code, 400)

    def test_api_build_failure_is_an_error(self):
        self.fake(stdout="boom", code=2)
        r = self.api("/api/v1/build", {"variant": "master"})
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.get_json()["error"]["code"], "build_failed")

    def test_api_build_with_failed_checks_still_returns_the_files(self):
        self.fake(stdout=("PDF: Stem_Resume.pdf\nPages: 3\nWords: 812\nMissing keywords: none\n"
                          "Problem: Pages: 3 over the limit of 2\n"), code=1, files=["Stem_Resume.pdf", "docx/Stem_Resume.docx"])
        r = self.api("/api/v1/build", {"variant": "master"})
        self.assertEqual(r.status_code, 200)
        body = r.get_json()
        self.assertTrue(body["ok"])
        data = body["data"]
        self.assertFalse(data["ok"])
        self.assertTrue(data["built"])
        self.assertEqual(data["headline"], "Pages: 3 over the limit of 2")
        self.assertEqual((data["pdf"], data["docx"]), ("Stem_Resume.pdf", "docx/Stem_Resume.docx"))

    def test_api_sweep(self):
        body = self.api("/api/v1/sweep", {"dry_run": True}).get_json()
        self.assertTrue(body["ok"])
        self.assertEqual(body["data"]["added"], 0)
        self.assertEqual(self.api("/api/v1/sweep", {"dry_run": "yes"}).status_code, 400)


if __name__ == "__main__":
    unittest.main()
