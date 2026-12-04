#!/usr/bin/env python3
"""Tests for the Approvals page (web/approvals.py): the only place a packet is approved for auto-submit.
Temp databases and a temp settings.yaml only.

Run from the kit root:  python3 -m unittest tests.test_approvals_page -v
"""
import pathlib
import re
import sys
import unittest

import yaml

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import _root  # noqa: E402,F401  (engine/ on sys.path)
from test_auto_submit_api import AutoBase  # noqa: E402
from test_packets import GH_URL, REPORT  # noqa: E402

BASE = "http://127.0.0.1:5057"
# R18: the fetch-metadata headers a browser sends when the user clicks a form button on the Approvals page.
CLICK = {"Sec-Fetch-Site": "same-origin", "Sec-Fetch-Mode": "navigate", "Sec-Fetch-User": "?1"}


class ApprovalsBase(AutoBase):
    def setUp(self):
        super().setUp()
        self.p2 = self.repo.create("postings", {"employer_id": self.emp["id"], "title": "Analyst, Ops",
                                                "url": "https://jobs.lever.co/example/abc"})
        self.p3 = self.repo.create("postings", {"employer_id": self.emp["id"], "title": "Analyst, Risk",
                                                "url": "https://x.test/1"})

    def three(self):
        """(approved, waiting, fill-only) packets."""
        approved = self.approved()
        waiting = self.save(self.p2["id"], url="https://jobs.lever.co/example/abc")
        fill = self.save(self.p3["id"], url="https://x.test/1", ats="other")
        return approved, waiting, fill

    def page(self):
        r = self.client.get("/approvals", base_url=BASE)
        self.assertEqual(r.status_code, 200)
        return r.get_data(as_text=True)

    def csrf(self):
        return re.search(r'name="csrf-token" content="([^"]+)"', self.page()).group(1)

    def act(self, pk, action, csrf=True, headers=CLICK, **kw):
        data = {"csrf_token": self.csrf()} if csrf else {}
        return self.client.post(f"/approvals/{pk['id']}/{action}", data=data, base_url=BASE, headers=headers, **kw)

    def status(self, pk):
        return self.repo.packet_view(pk["id"])["status"]

    def events(self):
        with self.repo.connect() as con:
            return [dict(r) for r in con.execute("SELECT actor, summary FROM events WHERE kind = 'packet'")]


class ApprovalsPageTest(ApprovalsBase):
    def test_page_lists_three_groups(self):
        approved, waiting, fill = self.three()
        html = self.page()
        self.assertIn("Auto-submit is on: 0 of 5 used today", html)
        self.assertIn("your password manager (browser) fills them; Mira never types a password.", html)
        for heading in ("Approved", "Waiting for approval", "Fill only"):
            self.assertIn(f">{heading} <span", html)
        self.assertIn("Analyst, Data", html)
        self.assertIn("Analyst, Ops", html)
        self.assertIn("Analyst, Risk", html)
        self.assertIn(f'action="/approvals/{approved["id"]}/revoke"', html)
        self.assertIn(f'action="/approvals/{waiting["id"]}/approve"', html)
        self.assertNotIn(f'/approvals/{fill["id"]}/', html)
        self.assertIn("you submit these yourself", html)
        self.assertIn(approved["resume_sha256"][:12], html)

    def test_rows_show_unmatched_labels(self):
        approved = self.approved()
        self.repo.mark_prefilled(approved["id"], REPORT)
        self.assertIn("Why Example Co?", self.page())

    def test_approve_post_needs_csrf(self):
        pk = self.save()
        r = self.act(pk, "approve", csrf=False)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.status(pk), "ready")

    def test_approve_post(self):
        pk = self.save()
        r = self.act(pk, "approve")
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r.headers["Location"].endswith("/approvals"))
        self.assertEqual(self.status(pk), "approved")
        self.assertIn({"actor": "user", "summary": "packet approved for auto-submit by the user"}, self.events())

    def test_approve_refused_when_off_shows_flash(self):
        pk = self.save()
        self.set_automation({"auto_submit": False})
        r = self.act(pk, "approve", follow_redirects=True)
        self.assertEqual(self.status(pk), "ready")
        self.assertIn("Auto-submit is off", r.get_data(as_text=True))
        self.assertNotIn(f'action="/approvals/{pk["id"]}/approve"', r.get_data(as_text=True))

    def test_off_page_hides_approve_buttons(self):
        pk = self.save()
        self.set_automation({"auto_submit": False})
        html = self.page()
        self.assertIn("Auto-submit is off. Turn it on with /setup automation.", html)
        self.assertNotIn(f'/approvals/{pk["id"]}/approve', html)

    def test_bad_settings_banner(self):
        self.set_automation({"auto_submit": True, "daily_cap": "five"})
        self.assertIn("automation.daily_cap", self.page())

    def test_revoke_post(self):
        pk = self.approved()
        r = self.act(pk, "revoke")
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.status(pk), "ready")
        self.assertIn({"actor": "user", "summary": "packet approval revoked"}, self.events())

    def test_revoke_needs_csrf(self):
        pk = self.approved()
        self.assertEqual(self.act(pk, "revoke", csrf=False).status_code, 400)
        self.assertEqual(self.status(pk), "approved")

    def test_no_api_route_approves(self):
        pk = self.save()
        for path in (f"/approvals/{pk['id']}/approve", f"/api/v1/packets/{pk['id']}/approve"):
            r = self.api("POST", path, json={})
            self.assertIn(r.status_code, (400, 403, 404, 405))
        self.assertEqual(self.status(pk), "ready")

    def test_approve_refused_for_applied_posting(self):
        """R15: a send logged by hand closes the packet: the route refuses it with a flash, no button is shown."""
        pk = self.save()
        self.repo.log_send(self.post["id"], self.out / "resume.pdf", actor="user")
        r = self.act(pk, "approve", follow_redirects=True)
        html = r.get_data(as_text=True)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.status(pk), "ready")
        self.assertIn(f"posting #{self.post['id']} is already applied; Mira will not submit it again", html)
        self.assertNotIn(f'action="/approvals/{pk["id"]}/approve"', html)

    def test_page_warns_about_an_earlier_press(self):
        """R17: a press stays visible after revoke, so the user does not re-approve blind."""
        pk = self.approved()
        self.repo.claim_auto_submit(pk["id"], automation=self.automation)
        self.repo.revoke_packet(pk["id"], actor="user")
        html = self.page()
        self.assertIn("Mira pressed Submit on ", html)
        self.assertIn("no confirmation logged. Check the employer&#39;s site before approving again.", html)

    def test_approval_posts_need_a_browser_click(self):
        """R18: a valid CSRF token is not enough; the POST must carry a user-clicked form's fetch-metadata headers."""
        approved = self.approved()
        ready = self.save(self.p2["id"], url="https://jobs.lever.co/example/abc")
        tried = [{}, {**CLICK, "Sec-Fetch-User": ""}, {k: v for k, v in CLICK.items() if k != "Sec-Fetch-User"},
                 {**CLICK, "Sec-Fetch-Mode": "cors"}, {**CLICK, "Sec-Fetch-Site": "none"}]
        for headers in tried:
            for pk, action, before in ((ready, "approve", "ready"), (approved, "revoke", "approved")):
                with self.subTest(action=action, headers=headers):
                    r = self.act(pk, action, headers=headers)
                    self.assertEqual(r.status_code, 403)
                    self.assertIn("Approve from the Approvals page in your browser.", r.get_data(as_text=True))
                    self.assertEqual(self.status(pk), before)
        self.assertEqual(self.act(approved, "revoke").status_code, 302)
        self.assertEqual(self.status(approved), "ready")
        self.assertEqual(self.act(ready, "approve").status_code, 302)
        self.assertEqual(self.status(ready), "approved")

    def test_approve_with_missing_resume_shows_a_flash(self):
        """F5: resume_missing (a NotFoundError) is a flash on the Approvals page, not a 404 page."""
        pk = self.save()
        self.repo.frozen_resume(pk).unlink()
        r = self.act(pk, "approve", follow_redirects=True)
        self.assertEqual(r.status_code, 200)
        self.assertIn(f"the frozen resume for packet #{pk['id']} is missing; rebuild the packet", r.get_data(as_text=True))
        self.assertEqual(self.status(pk), "ready")

    def test_page_escapes_titles(self):
        self.repo.update("postings", self.post["id"], {"title": "<script>alert(1)</script>"})
        self.approved()
        html = self.page()
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertIn("&lt;script&gt;", html)


class TodayFinishTest(ApprovalsBase):
    def setUp(self):
        super().setUp()
        persona = yaml.safe_load((HERE / "fixtures" / "persona" / "me" / "settings.yaml").read_text(encoding="utf-8"))
        self.set_automation({"auto_submit": True, "daily_cap": 5, "password_manager": "browser"})
        self.settings.write_text(yaml.safe_dump({**persona, "automation": {"auto_submit": True, "daily_cap": 5,
                                                                          "password_manager": "browser"}}),
                                 encoding="utf-8")

    def test_today_finish_lists_approved_prefilled(self):
        pk = self.approved()
        self.assertNotIn("Analyst, Data", self.client.get("/", base_url=BASE).get_data(as_text=True).split("finish-h")[-1])
        self.repo.mark_prefilled(pk["id"], REPORT)
        self.assertEqual(self.status(pk), "approved")
        for path in ("/", "/overview"):
            html = self.client.get(path, base_url=BASE).get_data(as_text=True)
            self.assertIn("Analyst, Data", html.split("finish-h")[-1], path)

    def test_packet_panel_shows_approval(self):
        pk = self.approved()
        html = self.client.get(f"/postings/{self.post['id']}", base_url=BASE).get_data(as_text=True)
        self.assertIn("approved", html.lower())
        self.assertIn('href="/approvals"', html)
        self.assertTrue(self.repo.packet_view(pk["id"])["approved_at"])


if __name__ == "__main__":
    unittest.main()
