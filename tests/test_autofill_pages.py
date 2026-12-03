#!/usr/bin/env python3
"""Page tests for the packet UI (plan task T8): Today's "Finish and submit", the posting's Packet panel, /log, the
pipeline card's resume hash and /files/packets|jd. Temp database and folders only.

Run from career/:  python3 -m unittest tracker/test_autofill_pages.py -v
"""
import datetime as dt
import hashlib
import pathlib
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import _root  # noqa: E402,F401  (engine/ on sys.path)
from _persona import init_repo  # noqa: E402

import repo  # noqa: E402
from test_packets import GH_URL, PDF, REPORT  # noqa: E402
from web import create_app  # noqa: E402

BASE = "http://127.0.0.1:5057"
PDF_SHA = hashlib.sha256(PDF).hexdigest()
XSS = "<script>alert(1)</script>"


def utc_stamp(local: dt.datetime) -> str:
    return local.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class PacketPagesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = self.dir = pathlib.Path(self.tmp.name)
        self.out = d / "out"
        self.out.mkdir()
        dirs = {"sent_dir": d / "sent", "packets_dir": d / "packets", "jd_dir": d / "jd", "out_dir": self.out}
        self.repo = repo.Repo(d / "t.db", **dirs)
        init_repo(self.repo)
        self.app = create_app(db_path=self.repo.db_path, testing=True, port=5057, profile_path=d / "profile.yaml",
                              **dirs)
        self.client = self.app.test_client()
        self.emp = self.repo.create("employers", {"name": "Example Co"})
        self.post = self.repo.create("postings", {"employer_id": self.emp["id"], "title": "Analyst, Data", "url": GH_URL})
        (self.out / "resume.pdf").write_bytes(PDF)
        self.jd = d / "jd.txt"
        self.jd.write_text("The job description", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def save(self, posting_id=None, url=GH_URL, **kw):
        return self.repo.save_packet(posting_id or self.post["id"], self.out / "resume.pdf", apply_url=url,
                                     jd=self.jd, **kw)

    def html(self, path, status=200):
        r = self.client.get(path, base_url=BASE)
        self.assertEqual(r.status_code, status, path)
        return r.get_data(as_text=True)

    def test_today_lists_prefilled_packets_only(self):
        other = self.repo.create("postings", {"employer_id": self.emp["id"], "title": "Ready Only Role"})
        self.save(other["id"], url="https://jobs.lever.co/acme/ready-only")
        pk = self.save()
        self.repo.mark_prefilled(pk["id"], {**REPORT, "unmatched": REPORT["unmatched"] + [
            {"label": XSS, "category": None, "reason": "no-value"}]})
        full = self.html("/")
        page = full[full.index('id="finish-h"'):]
        page = page[:page.index("</section>")]                       # only the Finish and submit panel
        self.assertIn("Finish and submit", page)
        self.assertIn("Analyst, Data", page)
        self.assertNotIn("Ready Only Role", page)                       # ready, not prefilled
        self.assertNotIn(XSS, full)
        self.assertIn(f'href="{GH_URL}" target="_blank" rel="noopener noreferrer">Open the form', page)
        self.assertIn("Prefilled ", page)
        self.assertIn("Fill these yourself: Why Example Co?, &lt;script&gt;", page)
        self.assertNotIn(XSS, page)
        self.assertNotIn("Nothing waiting. Prefilled packets appear here.", page)

    def test_today_empty_state(self):
        self.save()                                                     # ready, not prefilled
        self.assertIn("Nothing waiting. Prefilled packets appear here.", self.html("/overview"))

    def test_posting_packet_panel_and_no_packet_state(self):
        page = self.html(f"/postings/{self.post['id']}")
        self.assertIn('<h2 id="packet-h">Packet</h2>', page)
        self.assertIn("No packet yet. Claude creates one with ct.py packet.", page)
        pk = self.save(answers={"standard": {"willingToRelocate": True, "workArrangement": ["Hybrid", "On-site"],
                                             "salaryMin": "98000"},
                                "custom": [{"match": "why example co", "answer": XSS}]},
                       account_email="me@example.com")
        page = self.html(f"/postings/{self.post['id']}")
        self.assertNotIn("No packet yet", page)
        self.assertIn("Ready", page)
        self.assertIn("Greenhouse", page)
        self.assertNotIn("generic fill: check every field", page)
        self.assertIn(f'href="/files/packets/{pk["id"]}/resume.pdf"', page)
        self.assertIn(f"sha256 {PDF_SHA[:12]}", page)
        self.assertIn(f'href="/files/jd/{self.post["id"]}-{repo.local_today()}.txt"', page)
        for text in ("willingToRelocate", "Yes", "Hybrid, On-site", "98000", "why example co",
                     "Sign in with: me@example.com", "greenhouse/1234500001"):
            self.assertIn(text, page)
        self.assertLess(page.index("salaryMin"), page.index("why example co"))         # standard, then custom
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", page)
        self.assertNotIn(XSS, page)
        other = self.repo.create("postings", {"employer_id": self.emp["id"], "title": "Generic"})
        self.save(other["id"], url="https://careers.example.com/jobs/1")
        self.assertIn("generic fill: check every field", self.html(f"/postings/{other['id']}"))

    def test_log_page_groups_and_days_param(self):
        now = dt.datetime.now().replace(microsecond=0)
        today = now.date()
        self.repo.log_event("note", "today's note", posting_id=self.post["id"])
        for days, text in ((3, "three days ago"), (10, "ten days ago")):
            when = dt.datetime.combine(today - dt.timedelta(days=days), dt.time(12, 30))
            with self.repo.connect() as con:          # backdated rows: only a raw insert can set ts
                con.execute("INSERT INTO events (ts, kind, actor, summary) VALUES (?, 'note', 'user', ?)",
                            (utc_stamp(when), text))
        self.repo.log_event("note", XSS)
        page = self.html("/log")
        self.assertIn("<h1>Log</h1>", page)
        self.assertIn(f"<h2", page)
        self.assertIn(today.strftime("%a %-d %b"), page)
        three = today - dt.timedelta(days=3)
        self.assertIn(three.strftime("%a %-d %b"), page)
        self.assertIn("12:30", page)
        self.assertIn("today&#39;s note", page)
        self.assertIn(f'href="/postings/{self.post["id"]}"', page)
        self.assertIn("Example Co", page)
        self.assertNotIn("ten days ago", page)
        self.assertNotIn(XSS, page)
        self.assertIn("&lt;script&gt;", page)
        self.assertIn("ten days ago", self.html("/log?days=30"))
        for bad in ("0", "x", "91", "-1"):
            with self.subTest(days=bad):
                self.assertEqual(self.html(f"/log?days={bad}"), page)

    def test_log_empty_state(self):
        self.assertIn("No activity in the last 7 days.", self.html("/log"))
        self.assertIn("No activity in the last 30 days.", self.html("/log?days=30"))

    def test_files_serves_frozen_resume_and_jd_without_traversal(self):
        pk = self.save()
        r = self.client.get(f"/files/packets/{pk['id']}/resume.pdf", base_url=BASE)
        self.assertEqual((r.status_code, r.data), (200, PDF))
        jd_name = pathlib.Path(pk["jd_snapshot"]).name
        r = self.client.get(f"/files/jd/{jd_name}", base_url=BASE)
        self.assertEqual((r.status_code, r.data), (200, b"The job description"))
        (self.dir / "packets" / str(pk["id"]) / ".hidden.pdf").write_bytes(PDF)
        (self.dir / "jd" / "x.pdf").write_bytes(PDF)
        (self.dir / "t.pdf").write_bytes(PDF)
        for path in ("/files/packets/../t.db", "/files/packets/../t.pdf", "/files/packets/%2e%2e/t.pdf",
                     "/files/jd/x.pdf", f"/files/packets/{pk['id']}/.hidden.pdf", "/files/packets/1/none.pdf",
                     "/files/tracker/t.db"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path, base_url=BASE).status_code, 404)

    def test_pipeline_card_shows_sha_prefix(self):
        pk = self.save()
        self.repo.submit_packet(pk["id"])
        page = self.html("/pipeline")
        self.assertIn("resume.pdf", page)
        self.assertIn(f"sha256 {PDF_SHA[:12]}", page)

    def test_nav_has_log(self):
        self.assertIn('href="/log"', self.html("/settings"))         # Log moved under Settings > All pages
        self.assertIn("<h1>Log</h1>", self.html("/log"))


if __name__ == "__main__":
    unittest.main()
