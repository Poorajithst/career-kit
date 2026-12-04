#!/usr/bin/env python3
"""Tests for the simple Today page (web/daily.py): resume lookup, the role cards, Mark applied, the two-item menu.

Run from career/:  python3 -m unittest discover -s tracker -p 'test_*.py'
"""
import pathlib
import re
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import _root  # noqa: E402,F401  (engine/ on sys.path)
from _root import ENGINE  # noqa: E402
from _persona import init_repo  # noqa: E402

import repo  # noqa: E402
from web import create_app  # noqa: E402
from web.daily import fit_word, resume_for  # noqa: E402

BASE = "http://127.0.0.1:5057"

MASTER = {"file": "Me_Resume.pdf", "label": "Master resume", "tailored": False}


def make_career(root: pathlib.Path) -> pathlib.Path:
    """A minimal career dir: content/master.yaml and one variant, both with meta.file_stem."""
    (root / "content" / "variants").mkdir(parents=True)
    (root / "content" / "master.yaml").write_text("meta:\n  file_stem: Me_Resume\n")
    (root / "content" / "variants" / "data-analyst.yaml").write_text("meta:\n  file_stem: Me_Resume_Data_Analyst\n")
    return root


class ResumeForTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = pathlib.Path(self.tmp.name)
        self.career = make_career(root / "career")
        self.out = root / "out"
        self.out.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def pdf(self, name):
        (self.out / name).write_bytes(b"%PDF-1.4 test")

    def test_tailored(self):
        self.pdf("Me_Resume.pdf")
        self.pdf("Me_Resume_Data_Analyst.pdf")
        self.assertEqual(resume_for("data-analyst", self.career, self.out),
                         {"file": "Me_Resume_Data_Analyst.pdf", "label": "Data Analyst", "tailored": True})

    def test_variant_pdf_missing_falls_back_to_master(self):
        self.pdf("Me_Resume.pdf")
        self.assertEqual(resume_for("data-analyst", self.career, self.out), MASTER)

    def test_unknown_variant_falls_back(self):
        self.pdf("Me_Resume.pdf")
        self.assertEqual(resume_for("general", self.career, self.out), MASTER)

    def test_variant_none_falls_back(self):
        self.pdf("Me_Resume.pdf")
        self.assertEqual(resume_for(None, self.career, self.out), MASTER)

    def test_nothing_built(self):
        self.assertEqual(resume_for("data-analyst", self.career, self.out),
                         {"file": None, "label": "Master resume", "tailored": False})

    def test_variant_name_cannot_escape(self):
        self.pdf("Me_Resume.pdf")
        (self.career / "content" / "evil.yaml").write_text("meta:\n  file_stem: Me_Resume_Data_Analyst\n")
        self.pdf("Me_Resume_Data_Analyst.pdf")
        self.assertEqual(resume_for("../evil", self.career, self.out), MASTER)

    def test_pdf_subfolder_preferred(self):
        """30 Nov 2026: builds land in out/pdf/; the flat out/ copy is only a fallback."""
        (self.out / "pdf").mkdir()
        (self.out / "pdf" / "Me_Resume.pdf").write_bytes(b"%PDF-1.4 test")
        (self.out / "pdf" / "Me_Resume_Data_Analyst.pdf").write_bytes(b"%PDF-1.4 test")
        self.pdf("Me_Resume_Data_Analyst.pdf")
        self.assertEqual(resume_for("data-analyst", self.career, self.out),
                         {"file": "pdf/Me_Resume_Data_Analyst.pdf", "label": "Data Analyst", "tailored": True})
        self.assertEqual(resume_for(None, self.career, self.out),
                         {"file": "pdf/Me_Resume.pdf", "label": "Master resume", "tailored": False})

    def test_fit_word(self):
        self.assertEqual([fit_word(5), fit_word(4), fit_word(3), fit_word(None)],
                         ["Excellent", "Strong fit", "Stretch", ""])


class DailyPageTest(unittest.TestCase):
    """The app on a temp database, temp out/packets/jd/sent dirs and a temp career dir (never the real ones)."""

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
        self.app.config["CAREER_DIR"] = make_career(d / "career")
        self.client = self.app.test_client()
        self.emp = self.repo.create("employers", {"name": "Acme Analytics", "verdict": "SPONSORS"})

    def tearDown(self):
        self.tmp.cleanup()

    def pdf(self, name):
        (self.out / name).write_bytes(b"%PDF-1.4 test")

    def posting(self, title, fit=4, status="found", url="https://jobs.example/1", **kw):
        data = {"employer_id": self.emp["id"], "title": title, "url": url, "status": status, **kw}
        if fit is not None:
            data["fit"] = fit
        return self.repo.create("postings", data)

    def html(self, path="/"):
        r = self.client.get(path, base_url=BASE)
        self.assertEqual(r.status_code, 200, path)
        return r.get_data(as_text=True)

    def csrf(self):
        return re.search(r'name="csrf-token" content="([^"]+)"', self.html("/settings")).group(1)


class TodayCardsTest(DailyPageTest):
    def test_cards_show_only_fit_3_plus_sorted(self):
        self.pdf("Me_Resume.pdf")
        for title, fit in (("Role Five", 5), ("Role Three", 3), ("Role Four", 4), ("Role Two", 2), ("Role None", None)):
            self.posting(title, fit=fit)
        self.posting("Role Skipped", fit=5, status="skipped")
        page = self.html()
        shown = re.findall(r'<h3 class="role-title">Role (\w+)</h3>', page)
        self.assertEqual(shown, ["Five", "Four", "Three"])
        self.assertIn("1 more found but not scored yet", page)

    def test_card_shows_fit_resume_and_apply(self):
        self.pdf("Me_Resume.pdf")
        self.pdf("Me_Resume_Data_Analyst.pdf")
        p = self.posting("Security Ops TPM", fit=4, variant="data-analyst")
        page = self.html()
        self.assertIn("4/5", page)
        self.assertIn("Strong fit", page)
        self.assertIn('href="/files/out/Me_Resume_Data_Analyst.pdf"', page)
        self.assertIn("Data Analyst", page)
        self.assertRegex(page, r'href="https://jobs\.example/1"[^>]*target="_blank"[^>]*rel="noopener noreferrer"')
        self.assertIn(f'action="/today/applied/{p["id"]}"', page)

    def test_packet_apply_url_wins(self):
        self.pdf("Me_Resume.pdf")
        p = self.posting("Packet Role")
        jd = self.dir / "jd.txt"
        jd.write_text("The job description", encoding="utf-8")
        self.repo.save_packet(p["id"], self.out / "Me_Resume.pdf", apply_url="https://boards.example/apply", jd=jd)
        self.assertIn('href="https://boards.example/apply"', self.html())

    def test_unsafe_url_has_no_apply_link(self):
        self.pdf("Me_Resume.pdf")
        self.posting("Bad Link Role", url="javascript:alert(1)")
        page = self.html()
        self.assertIn("Bad Link Role", page)                            # the card is there ...
        self.assertNotIn("javascript:", page)                           # ... without the link
        self.assertNotIn("Apply ↗", page)

    def test_master_fallback_named(self):
        self.pdf("Me_Resume.pdf")
        self.posting("Fallback Role", variant="general")
        self.assertIn("Master resume (no tailored resume yet)", self.html())

    def test_no_pdf_no_mark_applied(self):
        self.posting("No PDF Role")
        page = self.html()
        self.assertNotIn("/today/applied/", page)
        self.assertIn("Build a resume first", page)

    def test_header_and_master_button(self):
        self.pdf("Me_Resume.pdf")
        page = self.html()
        self.assertIn("Jordan Example", page)
        self.assertIn('href="/files/out/Me_Resume.pdf"', page)
        self.assertIn("0 applied today", page)

    def test_finish_panel_only_when_prefilled(self):
        self.assertNotIn('id="finish-h"', self.html())

    def test_overview_keeps_old_today(self):
        page = self.html("/overview")
        self.assertIn('id="finish-h"', page)
        self.assertIn("Lottery weight", page)


class MarkAppliedTest(DailyPageTest):
    def setUp(self):
        super().setUp()
        self.pdf("Me_Resume.pdf")
        self.pdf("Me_Resume_Data_Analyst.pdf")
        self.pdf("Other.pdf")
        self.p = self.posting("Security Ops TPM", variant="data-analyst")

    def post(self, posting_id=None, **data):
        return self.client.post(f"/today/applied/{posting_id or self.p['id']}", base_url=BASE,
                                data={"csrf_token": self.csrf(), "next": "/", **data})

    def test_marks_applied_with_server_resolved_file(self):
        r = self.post(file="Other.pdf")                                 # a forged field is ignored
        self.assertEqual((r.status_code, r.headers["Location"]), (303, "/"))
        app = self.repo.list("applications", {"posting_id": self.p["id"]})
        self.assertEqual(len(app), 1)
        self.assertTrue(app[0]["resume_file"].endswith("Me_Resume_Data_Analyst.pdf"), app[0]["resume_file"])
        self.assertEqual(self.repo.get("postings", self.p["id"])["status"], "applied")
        page = self.html()
        self.assertIn("Marked applied", page)
        self.assertIn('id="applied-h"', page)
        self.assertNotIn(f'action="/today/applied/{self.p["id"]}"', page)

    def test_second_click_is_friendly(self):
        self.post()
        r = self.post()
        self.assertEqual(r.status_code, 303)
        self.assertIn("already applied", self.html().lower())

    def test_refuses_without_pdf(self):
        for name in ("Me_Resume.pdf", "Me_Resume_Data_Analyst.pdf"):
            (self.out / name).unlink()
        r = self.post()
        self.assertEqual(r.status_code, 303)
        self.assertEqual(self.repo.list("applications"), [])
        self.assertIn("Build a resume first", self.html())

    def test_requires_csrf(self):
        r = self.client.post(f"/today/applied/{self.p['id']}", base_url=BASE, data={"next": "/"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.repo.list("applications"), [])

    def test_unknown_posting(self):
        r = self.post(posting_id=9999)
        self.assertIn(r.status_code, (303, 404))
        self.assertEqual(self.repo.list("applications"), [])


class PacketAwareTest(MarkAppliedTest):
    """Final review C1/I2: a role with an autofill packet logs the packet's frozen resume, and closes the packet."""

    def packet(self, status="ready"):
        jd = self.dir / "jd.txt"
        jd.write_text("The job description", encoding="utf-8")
        return self.repo.save_packet(self.p["id"], self.out / "Me_Resume_Data_Analyst.pdf",
                                     apply_url="https://boards.example/apply", jd=jd, status=status)

    def test_open_packet_logs_frozen_copy_and_closes_packet(self):
        pk = self.packet()
        (self.out / "Me_Resume_Data_Analyst.pdf").write_bytes(b"%PDF-1.4 rebuilt later")   # out/ changes after freeze
        r = self.post()
        self.assertEqual(r.status_code, 303)
        app = self.repo.list("applications", {"posting_id": self.p["id"]})
        self.assertEqual(len(app), 1)
        self.assertEqual(app[0]["resume_sha256"], pk["resume_sha256"])
        self.assertEqual(self.repo.packet_for_posting(self.p["id"])["status"], "submitted")
        self.assertIn("Marked applied", self.html())

    def test_card_links_packet_resume(self):
        pk = self.packet()
        self.assertIn(f'href="/files/packets/{pk["id"]}/', self.html())

    def test_draft_packet_refuses(self):
        self.packet(status="draft")
        self.post()
        self.assertEqual(self.repo.list("applications"), [])
        self.assertIn("draft autofill packet", self.html())

    def test_changed_frozen_copy_is_not_called_already_applied(self):
        pk = self.packet()
        self.repo.frozen_resume(pk).write_bytes(b"%PDF-1.4 tampered")
        self.post()
        page = self.html()
        self.assertEqual(self.repo.list("applications"), [])
        self.assertIn("Frozen resume changed", page)
        self.assertNotIn("Already applied", page)

    def test_conflict_race_is_friendly(self):
        from unittest import mock
        with mock.patch.object(repo.Repo, "log_send",
                               side_effect=repo.ConflictError("rejected: UNIQUE constraint failed: applications.posting_id")):
            r = self.post()
        self.assertEqual(r.status_code, 303)
        page = self.html()
        self.assertIn("Already applied to this role.", page)
        self.assertNotIn("UNIQUE", page)


class TopBarCssTest(unittest.TestCase):
    """Final review I1: the sticky top bar must not cover anchor targets or sticky side panels."""

    def test_scroll_padding_and_sticky_offsets_use_topnav_height(self):
        static = ENGINE / "web" / "static"
        app_css = (static / "app.css").read_text()
        self.assertRegex(app_css, r"--topnav-h:\s*\d+px")
        self.assertRegex(app_css, r"scroll-padding-top:\s*calc\(var\(--topnav-h\)")
        for name, selector in (("pages.css", ".add-task"), ("playbook.css", ".prose-side")):
            css = (static / name).read_text()
            block = css[css.index(selector):]
            block = block[:block.index("}")]
            self.assertIn("var(--topnav-h)", block, f"{name} {selector}")


class NavTest(DailyPageTest):
    def nav_links(self, path):
        nav = re.search(r'<nav[^>]*aria-label="Main"[^>]*>(.*?)</nav>', self.html(path), re.S).group(1)
        return re.findall(r'<a [^>]*href="([^"]+)"[^>]*>([^<]+)</a>', nav)

    def test_menu_is_today_and_settings(self):
        links = [(h, t) for h, t in self.nav_links("/postings") if t != "Career Campaign"]
        self.assertEqual(links, [("/", "Today"), ("/settings", "Settings")])

    def test_settings_lists_all_pages(self):
        from web.pages import MORE_PAGES
        page = self.html("/settings")
        self.assertIn("All pages", page)
        for slug, label, _ in MORE_PAGES:
            with self.subTest(slug=slug):
                self.assertIn(f'href="/{slug}"', page)

    def test_old_pages_still_render(self):
        from web.pages import MORE_PAGES
        self.assertEqual([s for s, _, _ in MORE_PAGES],
                         ["overview", "plan", "log", "postings", "pipeline", "employers", "people", "evidence",
                          "stories", "resumes", "approvals", "playbook", "sweep", "wages"])
        for slug, label, _ in MORE_PAGES:
            with self.subTest(slug=slug):
                self.html(f"/{slug}")


if __name__ == "__main__":
    unittest.main()
