#!/usr/bin/env python3
"""Regression tests for the final review fixes (code review I-1, M-1, M-3 and the UI/UX findings UX-01 to UX-24).

Every test uses a temporary database; nothing touches me/tracker.db.

Run from career/:  python3 -m unittest discover -s tracker -p 'test_*.py'
"""
import datetime as dt
import pathlib
import re
import sqlite3
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import _root  # noqa: E402,F401  (engine/ on sys.path)
from _persona import plan  # noqa: E402
PLAN = plan()
from _root import ENGINE  # noqa: E402

from test_actions import ActionTest  # noqa: E402
from test_campaign import seed_wages  # noqa: E402
from test_pages import BASE, PageTest  # noqa: E402
from web import campaign, errors, postings, stories  # noqa: E402


def tonight_html(html):
    return re.search(r'<ol class="tonight-list">(.*?)</ol>', html, re.S).group(1)


class ResumesRedirectTest(ActionTest):
    """I-1: Log the send from a build-result page must land on a page that exists (was 405)."""

    def test_log_send_after_build_returns_to_resumes(self):
        self.fake(files=["Stem_Resume.pdf"])
        html = self.post("/resumes/build", {"variant": "master"}).get_data(as_text=True)
        form = re.search(r'<form method="post" action="/resumes/log-send".*?</form>', html, re.S).group(0)
        nxt = re.search(r'name="next" value="([^"]*)"', form).group(1)
        self.assertEqual(nxt, "/resumes")
        r = self.post("/resumes/log-send", {"posting_id": self.p1["id"], "file": "Stem_Resume.pdf", "next": nxt})
        self.assertEqual(r.status_code, 303)
        follow = self.get(r.headers["Location"])
        self.assertEqual(follow.status_code, 200)
        self.assertIn("Send logged", follow.get_data(as_text=True))
        for build_form in re.findall(r'<form method="post" action="/resumes/build".*?</form>', html, re.S):
            self.assertIn('name="next" value="/resumes"', build_form)

    def test_bad_log_send_after_build_lands_on_resumes(self):
        self.fake(files=["Stem_Resume.pdf"])
        self.post("/resumes/build", {"variant": "master"})
        r = self.post("/resumes/log-send", {"posting_id": self.p1["id"], "file": "nope.pdf", "next": "/resumes"})
        self.assertEqual(self.get(r.headers["Location"]).status_code, 200)

    def test_posting_is_preselected(self):
        (self.out / "Stem_Resume.pdf").write_bytes(b"%PDF")
        html = self.html(f"/resumes?posting_id={self.p3['id']}")
        self.assertRegex(html, r'<option value="%d" selected>' % self.p3["id"])

    def test_build_buttons_share_a_busy_group(self):
        html = self.html("/resumes")
        self.assertIn("data-busy-group", html)
        self.assertIn("data-busy-status-line", html)
        self.assertIn("data-busy-group", self.html("/sweep"))


class RunwayAfterRegistrationTest(unittest.TestCase):
    """M-3: after the registration the runway runs to the second attempt and the weeks keep their spacing."""

    def test_runway_extends_to_second_attempt(self):
        today = dt.date(2031, 3, 10)
        rw = campaign.runway(today, [], [], PLAN.milestones, PLAN.pace_start)
        xs = [w["x"] for w in rw["weeks"]]
        self.assertEqual(rw["end_kind"], "later")
        self.assertEqual(rw["weeks"][-1]["start"], campaign.monday(dt.date(2032, 2, 25)))
        self.assertEqual(xs, sorted(set(xs)))                     # strictly increasing: nothing stacks
        self.assertLess(xs.count(campaign.TRACK_END), 2)
        kinds = {m["kind"]: m["x"] for m in rw["markers"]}
        self.assertEqual(kinds["later"], campaign.TRACK_END)
        self.assertLess(kinds["registration"], kinds["later"])
        self.assertLess(rw["now"], campaign.TRACK_END)

    def test_runway_before_registration_is_unchanged(self):
        rw = campaign.runway(dt.date(2030, 11, 22), [], [], PLAN.milestones, PLAN.pace_start)
        self.assertEqual(rw["end_kind"], "registration")
        self.assertEqual({m["kind"]: m["x"] for m in rw["markers"]}["later"], 100.0)

    def test_countdown_line(self):
        self.assertEqual(campaign.countdown(dt.date(2030, 11, 22), PLAN.milestones),
                         "80 days to the 10 Feb gate · 94 days to the H-1B registration (24 Feb, estimated)")
        self.assertIn("the second attempt (25 Feb 2032)", campaign.countdown(dt.date(2031, 3, 10), PLAN.milestones))


class TonightTest(PageTest):
    """UX-01, UX-02, UX-03, UX-05, UX-07: the Tonight queue offers the next move for each posting."""

    def setUp(self):
        super().setUp()
        seed_wages(self.repo.db_path)
        self.repo.update("tasks", self.task["id"], {"status": "done"})
        self.repo.delete("applications", self.app_row["id"])
        self.seattle = self.repo.create("postings", {"employer_id": self.acme["id"], "title": "Seattle TPM",
                                                     "url": "https://jobs.example/s", "fit": 4,
                                                     "location": "Seattle, Washington, USA"})

    def test_posting_rows_carry_badges_and_actions(self):
        q = tonight_html(self.html("/overview"))
        row = re.search(r'<li class="due-item" id="due-posting-%d".*?</li>' % self.seattle["id"], q, re.S).group(0)
        self.assertIn("L4 ≥ $158.4K", row)
        self.assertIn("Sponsors", row)
        self.assertIn('href="https://jobs.example/s" target="_blank" rel="noopener noreferrer"', row)
        self.assertIn(">Open posting<", row)
        self.assertIn(f'href="/resumes?posting_id={self.seattle["id"]}"', row)
        self.assertIn(">Tailor<", row)

    def test_unsafe_link_is_not_offered(self):
        self.repo.update("postings", self.seattle["id"], {"url": "javascript:alert(1)"})
        q = tonight_html(self.html("/overview"))
        self.assertNotIn("Open posting", q)
        self.assertNotIn("javascript:", q)

    def test_in_flight_postings_come_first(self):
        tailor = self.repo.create("postings", {"employer_id": self.acme["id"], "title": "Tailor me", "fit": 3,
                                               "status": "tailoring"})
        q = tonight_html(self.html("/overview"))
        self.assertLess(q.index("Log the send: Gov PM"), q.index("Build the resume: Tailor me"))
        self.assertLess(q.index("Build the resume: Tailor me"), q.index("Apply: Seattle TPM"))
        self.assertIn(f'href="/resumes?posting_id={tailor["id"]}">Build<', q)
        self.assertIn(f'href="/resumes?posting_id={self.p3["id"]}#log-send">Log the send<', q)

    def test_duplicate_titles_get_the_city(self):
        self.repo.create("postings", {"employer_id": self.acme["id"], "title": "Seattle TPM", "fit": 4,
                                      "location": "Austin, Texas, USA"})
        q = tonight_html(self.html("/overview"))
        self.assertIn("Apply: Seattle TPM (Seattle)", q)
        self.assertIn("Apply: Seattle TPM (Austin)", q)

    def test_footer_counts_instead_of_nothing_waiting(self):
        html = self.html("/overview")
        foot = re.search(r'<p class="tonight-foot">(.*?)</p>', html, re.S).group(1)
        self.assertNotIn("Nothing waiting", foot)
        self.assertIn("shortlisted", foot)
        self.assertIn("in Tonight", foot)
        self.assertNotIn("Preview sweep", foot)

    def test_countdown_and_pace_before_wave_1(self):
        html = self.html("/overview")
        self.assertIn('<p class="countdown">', html)
        if dt.date.today() < PLAN.pace_start:
            self.assertIn("Your pace starts", html)
            self.assertNotIn('class="pace-mark"', html)

    def test_pace_behind_only_once_live(self):
        before = campaign.pace(campaign.runway(dt.date(2030, 11, 22), [], [], PLAN.milestones, PLAN.pace_start), dt.date(2030, 11, 22), PLAN.weekly_target, PLAN.pace_start)
        live = campaign.pace(campaign.runway(dt.date(2030, 12, 31), [], [], PLAN.milestones, PLAN.pace_start), dt.date(2030, 12, 31), PLAN.weekly_target, PLAN.pace_start)
        self.assertEqual((before["behind"], before["days_to_start"]), (False, 18))
        self.assertTrue(live["behind"])


class PostingPagesTest(PageTest):
    """UX-04, UX-06, UX-10, UX-11, UX-12, UX-15."""

    NOTES = ("sweep 2026-11-27; relevance 1 | score 2026-11-27: fit 4; APPLY (top10 #1): operations "
             "dashboards Met (SQL/Tableau); finance domain Partial; dbt Gap")

    def test_next_action_follows_status(self):
        self.repo.update("postings", self.p1["id"], {"status": "tailoring"})
        html = self.html(f"/postings/{self.p1['id']}")
        self.assertIn("Build the master resume, then Log the send", html)
        self.assertIn(f'href="/resumes?posting_id={self.p1["id"]}"', html)
        self.repo.update("postings", self.p1["id"], {"status": "ready"})
        self.assertIn("Submit the application yourself, then Log the send", self.html(f"/postings/{self.p1['id']}"))

    def test_fit_notes_become_a_table(self):
        self.assertEqual(postings.fit_rows(self.NOTES), [("operations dashboards", "Met", "SQL/Tableau"),
                                                         ("finance domain", "Partial", ""), ("dbt", "Gap", "")])
        self.repo.update("postings", self.p1["id"], {"notes": self.NOTES})
        html = self.html(f"/postings/{self.p1['id']}")
        self.assertIn('<table class="fit-table">', html)
        self.assertIn("<summary>Notes</summary>", html)

    def test_no_cli_commands_in_ui_copy(self):
        self.repo.delete("applications", self.app_row["id"])
        for path in ("/pipeline", f"/postings/{self.p1['id']}", "/postings?q=zzz-none"):
            html = self.html(path)
            self.assertNotIn("python3", html, path)
            self.assertNotIn("phase 5", html, path)
        self.assertIn('href="/resumes#log-send"', self.html("/pipeline"))

    def test_skip_with_reason_naming_and_rule(self):
        html = self.html("/postings")
        self.assertIn(">Skip with reason</label>", html)
        self.assertIn("data-bulk-submit>Skip with reason</button>", html)
        self.assertNotIn("Skip selected", html)
        r = self.post("/postings/skip", {"ids": [str(self.p1["id"])], "reason": " ", "next": "/postings"})
        self.assertEqual(r.headers["Location"], "/postings")
        self.assertEqual(self.repo.get("postings", self.p1["id"])["status"], "found")
        self.assertIn("Skip with reason: give a reason", self.html("/postings"))

    def test_sort_control_and_groups(self):
        self.repo.update("postings", self.p2["id"], {"found": "2026-11-01"})
        html = self.html("/postings")
        self.assertIn('<select id="f-sort" name="sort">', html)
        heads = re.findall(r'<th scope="colgroup" colspan="7">([^<]+)</th>', html)
        self.assertEqual(heads, ["Fit 3", "Not scored", "Other statuses"])
        newest = self.html("/postings?sort=employer")
        self.assertLess(newest.index('id="posting-%d"' % self.p1["id"]), newest.index('id="posting-%d"' % self.p3["id"]))
        self.assertNotIn('scope="colgroup"', newest)                 # groups only in the best-fit order
        self.assertEqual(self.get("/postings?sort=bogus").status_code, 200)

    def test_row_checkbox_has_a_large_hit_area(self):
        self.assertIn('<label class="check-hit"><input type="checkbox" name="ids"', self.html("/postings"))
        self.assertIn('class="phone-only">, Data analytics', self.html("/employers"))


class FormErrorTest(PageTest):
    """UX-08, UX-09, UX-18: plain-words errors, kept input, the user stays on the page."""

    def test_human_messages(self):
        cases = {
            "contacts: required field(s) missing: name": ("Add a name.", "name"),
            "decision must be one of: apply, stretch, skip (got '')": (
                "Pick a decision: Apply, Apply as stretch or Skip with reason.", "decision"),
            "fit must be between 1 and 5 (got 9)": ("Pick a fit from 1 to 5.", "fit"),
            "status must be one of: a, b (got 'x')": ("Pick a status from the list.", "status"),
        }
        for raw, want in cases.items():
            self.assertEqual(errors.human(raw), want)
        msg, field = errors.human("date: expected a date as YYYY-MM-DD, got '31-02-2026'")
        self.assertTrue(msg.startswith("Enter the date as a date, for example 20"))
        self.assertEqual(field, "date")

    def test_add_contact_keeps_input_and_names_the_field(self):
        r = self.post("/people", {"name": "", "notes": "Met at ASIS", "channel": "LinkedIn", "next": "/people",
                                  "form_id": "add-contact"})
        self.assertEqual(r.status_code, 303)
        self.assertEqual(r.headers["Location"], "/people#add-contact")
        html = self.html("/people")
        self.assertIn("Not saved: Add a name.", html)
        self.assertIn(">Met at ASIS</textarea>", html)
        self.assertIn('value="LinkedIn"', html)
        self.assertRegex(html, r'id="c-name"[^>]*aria-invalid="true"[^>]*autofocus')
        self.assertNotIn("Not saved", self.html("/people"))             # shown once

    def test_add_task_bad_date_keeps_title(self):
        self.post("/plan", {"title": "Call DSO", "due": "next week", "next": "/plan", "form_id": "add-task"})
        html = self.html("/plan")
        self.assertIn('value="Call DSO"', html)
        self.assertIn("Enter the due date as a date", html)

    def test_add_claim_bad_date_keeps_input(self):
        self.post("/evidence", {"claim": "Ran 3 sites", "source": "Memo", "status": "bogus",
                                "next": "/evidence", "form_id": "add-claim"})
        html = self.html("/evidence")
        self.assertIn(">Ran 3 sites</textarea>", html)
        self.assertIn('value="Memo"', html)
        self.assertIn("Not saved: Pick a status from the list.", html)
        r = self.post("/evidence", {"claim": "No source", "next": "/evidence", "form_id": "add-claim"})
        self.assertRegex(r.get_data(as_text=True), r'id="a-source"[^>]*aria-invalid="true"[^>]*autofocus')

    def test_score_error_flash_in_plain_words(self):
        self.post(f"/postings/{self.p1['id']}/score", {"fit": "4", "next": "/postings?status=found"})
        self.assertIn("Not saved: Pick a decision", self.html("/postings?status=found"))

    def test_api_keeps_repository_messages(self):
        r = self.client.post("/api/v1/contacts", json={"notes": "x"}, base_url=BASE,
                             headers={"Authorization": f"Bearer {self.app.config['API_TOKEN']}"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("required field(s) missing: name", r.get_json()["error"]["message"])

    def test_one_name_for_logging_a_contact(self):
        html = self.html(f"/people/{self.repo.create('contacts', {'name': 'Ann'})['id']}")
        self.assertIn(">Log the contact</button>", html)
        self.assertNotIn("touch", html.lower())


class SmallFixesTest(PageTest):
    """UX-14, UX-19, UX-24."""

    def test_control_borders_reach_3_to_1(self):
        css = (ENGINE / "web" / "static" / "tokens.css").read_text()

        def lum(hexcode):
            c = [int(hexcode[i:i + 2], 16) / 255 for i in (1, 3, 5)]
            c = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
            return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]

        def ratio(a, b):
            hi, lo = sorted((lum(a), lum(b)), reverse=True)
            return (hi + 0.05) / (lo + 0.05)

        light, dark = re.findall(r"--rule-strong: (#[0-9A-Fa-f]{6})", css)[:2]
        for bg in ("#FFFFFF", "#F5F7FA"):
            self.assertGreaterEqual(ratio(light, bg), 3.0)
        for bg in ("#161D26", "#0F141B"):
            self.assertGreaterEqual(ratio(dark, bg), 3.0)
        self.assertIn("--navy: #1F3A5F;", css)                            # named colours unchanged
        self.assertIn("--saffron: #B7700A;", css)

    def test_star_filled_ignores_placeholders(self):
        for text in ("Plan accepted? Dates? (to supply)", "Status (to supply)", "In progress (dates to supply)",
                     "Why? Who?", "", None):
            self.assertFalse(stories.is_filled(text), text)
        self.assertTrue(stories.is_filled("Took it to 100% with retention validated"))
        self.repo.create("stories", {"title": "Skeleton", "situation": "S.", "task": "T.", "action": "A.",
                                     "result": "Status (to supply)"})
        self.assertIn("3 of 4", self.html("/stories"))

    def test_own_404_page(self):
        r = self.get("/no-such-page")
        html = r.get_data(as_text=True)
        self.assertEqual(r.status_code, 404)
        self.assertIn("<h1>Page not found</h1>", html)
        self.assertIn("That page does not exist.", html)
        self.assertNotIn("Not Found", html)
        self.assertIn("Posting #999 does not exist.", self.get("/postings/999").get_data(as_text=True))

    def test_form_posts_keep_their_origin(self):
        # Referrer-Policy no-referrer made Chrome send "Origin: null" on every plain form POST, which the CSRF
        # check refuses (403). same-origin keeps the Origin for the app's own forms and still hides it cross-site.
        self.assertEqual(self.get("/").headers["Referrer-Policy"], "same-origin")
        r = self.client.post("/plan", data={"title": "x", "csrf_token": self.token()},
                             headers={"Origin": "null"}, base_url=BASE)
        self.assertEqual(r.status_code, 403)                              # an opaque origin is still refused

    def test_comms_intro_points_to_the_app(self):
        from web import comms
        intro, _ = comms.split_templates("# T\nDrafts. Log every send: `python3 engine/ct.py add x`. Fill.\n## A\nx")
        self.assertNotIn("python3", intro)
        self.assertIn("[People](/people)", intro)


if __name__ == "__main__":
    unittest.main()
