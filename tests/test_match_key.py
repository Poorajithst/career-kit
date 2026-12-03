#!/usr/bin/env python3
"""Tests for match_key and detect_ats (contract section 6). Pure functions; no database.

Run from career/:  python3 -m unittest tracker/test_match_key.py -v
"""
import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import _root  # noqa: E402,F401  (engine/ on sys.path)

from match_key import detect_ats, match_key  # noqa: E402

# Contract section 6, rows 1-16 (row 17 is the ValueError case).
ROWS = {
    1: ("https://job-boards.greenhouse.io/exampleco/jobs/1234500001", "greenhouse/1234500001"),
    2: ("https://boards.greenhouse.io/exampleco/jobs/1234500001?gh_src=abc#app", "greenhouse/1234500001"),
    3: ("https://www.exampleco.com/careers/jobs?gh_jid=1234500001", "greenhouse/1234500001"),
    4: ("https://boards.greenhouse.io/embed/job_app?for=exampleco&token=1234500001", "greenhouse/1234500001"),
    5: ("https://jobs.ashbyhq.com/openai/c414f15f-60c4-40b5-a896-d2ad6c7f4415/application",
        "ashby/c414f15f-60c4-40b5-a896-d2ad6c7f4415"),
    6: ("https://jobs.ashbyhq.com/openai/6fd50ace-941b-4559-992f-e53f9b76c9a0",
        "ashby/6fd50ace-941b-4559-992f-e53f9b76c9a0"),
    7: ("https://openai.com/careers/x?ashby_jid=c414f15f-60c4-40b5-a896-d2ad6c7f4415",
        "ashby/c414f15f-60c4-40b5-a896-d2ad6c7f4415"),
    8: ("https://kcura.wd1.myworkdayjobs.com/External_Career_Site/job/Illinois/"
        "Senior-Program-Manager---Public-Sector_26-0562", "kcura.wd1.myworkdayjobs.com/_26-0562"),
    9: ("https://kcura.wd1.myworkdayjobs.com/en-US/External_Career_Site/job/Illinois/"
        "Senior-Program-Manager---Public-Sector_26-0562/apply/applyManually", "kcura.wd1.myworkdayjobs.com/_26-0562"),
    10: ("https://jobs.lever.co/acme/0b3e4c1a-1111-2222-3333-444455556666/apply?lever-source=LinkedIn",
         "jobs.lever.co/acme/0b3e4c1a-1111-2222-3333-444455556666"),
    11: ("https://careers-acme.icims.com/jobs/12345/security-program-manager/job?in_iframe=1",
         "careers-acme.icims.com/jobs/12345"),
    12: ("https://careers-acme.icims.com/jobs/12345/security-program-manager/login", "careers-acme.icims.com/jobs/12345"),
    13: ("https://www.amazon.jobs/en/jobs/10614365", "amazon.jobs/jobs/10614365"),
    14: ("https://apply.careers.microsoft.com/careers/job/1970393557074661",
         "apply.careers.microsoft.com/job/1970393557074661"),
    15: ("https://www.google.com/about/careers/applications/jobs/results/116955290540090054-technical-program-manager/",
         "google.com/about/careers/applications/jobs/results/116955290540090054-technical-program-manager"),
    16: ("HTTPS://Jobs.Lever.co/Acme/abc/", "jobs.lever.co/acme/abc"),
}


class MatchKeyTest(unittest.TestCase):
    def test_contract_examples(self):
        for n, (url, key) in ROWS.items():
            with self.subTest(row=n):
                self.assertEqual(match_key(url), key)
        with self.subTest(row=17):
            with self.assertRaises(ValueError):
                match_key("ftp://example.com/x")

    def test_variants_still_match(self):
        wd = "kcura.wd1.myworkdayjobs.com/_26-0562"
        base = ROWS[8][0]
        for url in (base + "?source=LinkedIn", base + "#top", base + "/apply/autofillWithResume",
                    base + "/", base.replace("https://kcura", "https://KCURA").replace(".com/", ".com:443/", 1)):
            with self.subTest(url=url):
                self.assertEqual(match_key(url), wd)
        ashby = ROWS[5][1]
        for url in (ROWS[5][0] + "/", ROWS[5][0].replace("openai", "OpenAI")):
            with self.subTest(url=url):
                self.assertEqual(match_key(url), ashby)
        self.assertEqual(match_key("https://job-boards.greenhouse.io/exampleco/jobs/1234500001/"),
                         "greenhouse/1234500001")

    def test_more_variants(self):
        cases = [
            ("https://job-boards.greenhouse.io//exampleco//jobs/1234500001#app", "greenhouse/1234500001"),
            ("https://www.amazon.jobs/en-gb/jobs/10614365/some-title?cmpid=x", "amazon.jobs/jobs/10614365"),
            ("https://careers.eightfold.ai/careers?pid=123456&domain=x", "careers.eightfold.ai/job/123456"),
            ("https://jobs.lever.co/acme/abc/apply/application/", "jobs.lever.co/acme/abc"),
            ("http://www.example.com:8080/Careers/Apply", "example.com/careers"),
            ("https://example.com/", "example.com"),
        ]
        for url, key in cases:
            with self.subTest(url=url):
                self.assertEqual(match_key(url), key)

    def test_bad_urls_raise(self):
        for url in ("", "not a url", "javascript:alert(1)", "https:///nohost", "https://www./x", "mailto:a@b.c", None, 12):
            with self.subTest(url=url):
                with self.assertRaises(ValueError):
                    match_key(url)

    def test_workday_without_req_falls_back(self):
        self.assertEqual(match_key("https://acme.wd5.myworkdayjobs.com/Careers"), "acme.wd5.myworkdayjobs.com/careers")

    def test_detect_ats(self):
        expected = {1: "greenhouse", 5: "ashby", 8: "workday", 10: "lever", 11: "icims", 13: "amazon",
                    14: "eightfold", 15: "google"}
        for n, ats in expected.items():
            with self.subTest(row=n):
                self.assertEqual(detect_ats(ROWS[n][0]), ats)
        self.assertEqual(detect_ats(ROWS[3][0]), "greenhouse")
        self.assertEqual(detect_ats("https://example.com/jobs/1"), "other")
        with self.assertRaises(ValueError):
            detect_ats("ftp://example.com/x")


if __name__ == "__main__":
    unittest.main()
