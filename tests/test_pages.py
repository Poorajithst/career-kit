#!/usr/bin/env python3
"""Route tests for the phase-3 pages: Today, Postings, Pipeline, Employers, Plan.

Each page: GET renders (200), a POST changes data through the repository, CSRF is enforced, and the fetch
("X-Fragment: 1") path returns only the changed HTML. Every test uses a temporary database.

Run from career/:  python3 -m unittest discover -s tracker -p 'test_*.py'
"""
import datetime as dt
import pathlib
import re
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import _root  # noqa: E402,F401  (engine/ on sys.path)
from _persona import plan  # noqa: E402
PLAN = plan()
from _persona import init_repo  # noqa: E402

import repo  # noqa: E402
from web import create_app  # noqa: E402

BASE = "http://127.0.0.1:5057"
TODAY = dt.date.today()


def iso(days):
    return (TODAY + dt.timedelta(days=days)).isoformat()


class PageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = pathlib.Path(self.tmp.name)
        self.repo = repo.Repo(d / "t.db", sent_dir=d / "sent")
        init_repo(self.repo)
        self.app = create_app(db_path=self.repo.db_path, testing=True, port=5057, sent_dir=d / "sent",
                              out_dir=d / "out")
        self.client = self.app.test_client()
        r = self.repo
        self.acme = r.create("employers", {"name": "Acme", "verdict": "SPONSORS", "priority": 1, "track": 1,
                                           "h1b_count": "1,200 initial FY2025"})
        self.zeta = r.create("employers", {"name": "Zeta", "verdict": "AVOID", "priority": 2, "track": 1,
                                           "h1b_count": "~4,000 LCAs", "restrictions": "US citizens only"})
        self.p1 = r.create("postings", {"employer_id": self.acme["id"], "title": "Data Analyst",
                                        "url": "https://jobs.example/1", "location": "Seattle"})
        self.p2 = r.create("postings", {"employer_id": self.acme["id"], "title": "Infra TPM", "fit": 3})
        self.p3 = r.create("postings", {"employer_id": self.zeta["id"], "title": "Gov PM", "status": "ready"})
        self.app_row = r.create("applications", {"posting_id": self.p3["id"], "next_action": "Chase recruiter",
                                                 "next_date": iso(-2)})
        self.task = r.create("tasks", {"title": "Book attorney consult", "due": iso(-1), "owner": "Jordan Example"})
        r.create("tasks", {"title": "Later thing", "due": iso(30)})
        r.create("tasks", {"title": "Old finished", "due": iso(-9), "status": "done"})

    def tearDown(self):
        self.tmp.cleanup()

    # helpers
    def get(self, path):
        return self.client.get(path, base_url=BASE)

    def html(self, path):
        r = self.get(path)
        self.assertEqual(r.status_code, 200, path)
        return r.get_data(as_text=True)

    def token(self):
        return re.search(r'name="csrf-token" content="([^"]+)"', self.html("/plan")).group(1)

    def post(self, path, data=None, fragment=False, csrf=True):
        data = dict(data or {})
        headers = {"Origin": BASE}
        if csrf:
            data.setdefault("csrf_token", self.token())
        if fragment:
            headers["X-Fragment"] = "1"
        return self.client.post(path, data=data, headers=headers, base_url=BASE)


class TodayTest(PageTest):
    def test_today_shows_due_counts_and_countdown(self):
        html = self.html("/overview")
        self.assertIn("<h1>Today</h1>", html)
        self.assertIn("Book attorney consult", html)
        self.assertIn("Zeta: Chase recruiter", html)                 # application follow-up
        self.assertIn("1 day overdue", html)
        self.assertIn("2 days overdue", html)
        self.assertNotIn("Later thing", html)                        # beyond 7 days
        self.assertNotIn("Old finished", html)
        self.assertRegex(html, r"Search check-in: <time[^>]*>10 Feb 2031</time>")       # the runway's date list
        self.assertRegex(html, r"H-1B registration: <time[^>]*>24 Feb 2031</time>")
        self.assertIn("1 waiting for an apply-or-skip call", html)   # p1 has no fit
        self.assertIn("1 shortlisted", html)                         # p2: found, fit 3

    def test_done_from_today_returns_the_item_fragment(self):
        r = self.post(f"/plan/{self.task['id']}/status", {"status": "done", "view": "today"}, fragment=True)
        self.assertEqual(r.status_code, 200)
        body = r.get_data(as_text=True)
        self.assertTrue(body.lstrip().startswith(f'<li class="due-item is-closed" id="due-task-{self.task["id"]}"'))
        self.assertIn("Reopen", body)
        self.assertEqual(self.repo.get("tasks", self.task["id"])["status"], "done")


    def test_today_personal_header(self):
        from web import campaign
        html = self.html("/overview")
        self.assertIn("Jordan Example", html)
        self.assertIn(PLAN.goal, html)
        self.assertRegex(html, r"(Morning|Afternoon|Evening), Jordan Example\.")

    def test_today_runway_svg_and_list_fallback(self):
        html = self.html("/overview")
        self.assertRegex(html, r'<svg[^>]*role="img"')
        listed = re.search(r'<ol class="runway-dates">(.*?)</ol>', html, re.S)
        self.assertIsNotNone(listed)
        self.assertIn("10 Feb 2031", listed.group(1))
        self.assertIn("This week:", html)                               # the pace line under the runway

    def test_today_tonight_queue(self):
        html = self.html("/overview")
        queue = re.search(r'<ol class="tonight-list">(.*?)</ol>', html, re.S).group(1)
        self.assertLess(queue.index("Zeta: Chase recruiter"), queue.index("Book attorney consult"))  # most overdue first
        self.assertIn("Mark done", queue)
        self.assertNotIn("Infra TPM", queue)                            # fit 3 is not shortlisted for tonight
        self.repo.update("postings", self.p2["id"], {"fit": 4})
        self.assertIn("Apply: Infra TPM", self.html("/overview"))

    def test_tonight_more_due_hint(self):
        self.repo.create("tasks", {"title": "Confirm OPT end date", "due": iso(3)})
        for i in range(3):
            self.repo.create("postings", {"employer_id": self.acme["id"], "title": f"Shortlisted {i}", "fit": 4})
        html = self.html("/overview")
        queue = re.search(r'<ol class="tonight-list">(.*?)</ol>', html, re.S).group(1)
        self.assertNotIn("Confirm OPT end date", queue)             # 2 overdue + 3 postings fill the five slots
        self.assertRegex(html, r'<a href="/plan">\+1 more due this week</a>')
        self.repo.update("tasks", self.task["id"], {"status": "done"})
        self.assertNotIn("more due this week", self.html("/overview"))     # everything due now fits

    def test_today_empty_db_renders(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = pathlib.Path(tmp)
            empty = repo.Repo(d / "e.db", sent_dir=d / "sent")
            empty.init()
            app = create_app(db_path=empty.db_path, testing=True, port=5057, sent_dir=d / "sent", out_dir=d / "out")
            r = app.test_client().get("/overview", base_url=BASE)
            self.assertEqual(r.status_code, 200)
            html = r.get_data(as_text=True)
            self.assertIn("Nothing due tonight. Score new postings or run a sweep.", html)
            self.assertIn("Nothing waiting. Run a sweep for new postings.", html)
            self.assertRegex(html, r'<svg[^>]*role="img"')

    def test_nav_groups(self):
        nav = re.search(r'<nav[^>]*aria-label="Main"[^>]*>(.*?)</nav>', self.html("/plan"), re.S).group(1)
        links = [t for t in re.findall(r'<a [^>]*>([^<]+)</a>', nav) if t != "Career Campaign"]
        self.assertEqual(links, ["Today", "Settings"])
        self.assertNotIn('class="clock"', self.html("/plan"))          # the runway is the only countdown


class PostingsTest(PageTest):
    def test_list_filters_and_safe_links(self):
        html = self.html("/postings")
        for title in ("Data Analyst", "Infra TPM", "Gov PM"):
            self.assertIn(title, html)
        self.assertIn('href="https://jobs.example/1" target="_blank" rel="noopener noreferrer"', html)
        html = self.html(f"/postings?status=found&employer_id={self.acme['id']}&fit=none")
        self.assertIn("Data Analyst", html)
        self.assertNotIn("Infra TPM", html)                          # fit 3, not unscored
        self.assertNotIn(">Gov PM<", html)
        self.assertIn("Gov PM", self.html("/postings?q=gov"))
        self.assertEqual(self.get("/postings?status=bogus&fit=99").status_code, 200)   # bad filters are ignored

    def test_javascript_urls_and_markup_are_never_live(self):
        self.repo.create("postings", {"employer_id": self.acme["id"], "title": "<script>alert(1)</script>",
                                      "url": "javascript:alert(1)"})
        html = self.html("/postings")
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html)
        self.assertNotIn('href="javascript:', html)

    def test_score_sets_fit_status_and_appends_reason(self):
        r = self.post(f"/postings/{self.p1['id']}/score", {"fit": "4", "decision": "apply", "reason": "Strong match"})
        self.assertEqual(r.status_code, 303)
        row = self.repo.get("postings", self.p1["id"])
        self.assertEqual((row["fit"], row["status"]), (4, "tailoring"))
        self.assertRegex(row["notes"], r"^score \d{4}-\d{2}-\d{2}: fit 4; APPLY: Strong match$")
        r = self.post(f"/postings/{self.p1['id']}/score", {"fit": "2", "decision": "skip", "reason": "Two gaps"},
                      fragment=True)
        body = r.get_data(as_text=True)
        self.assertEqual(r.headers.get("X-Fragment"), "1")
        self.assertTrue(body.lstrip().startswith(f'<tbody id="posting-{self.p1["id"]}"'))
        self.assertIn("is-updated", body)
        row = self.repo.get("postings", self.p1["id"])
        self.assertEqual((row["fit"], row["status"]), (2, "skipped"))
        self.assertEqual(row["notes"].count("\n"), 1)                 # both calls kept, one per line

    def test_score_validation(self):
        r = self.post(f"/postings/{self.p1['id']}/score", {"fit": "4", "decision": "skip"}, fragment=True)
        self.assertEqual(r.status_code, 400)
        self.assertIn("give a reason", r.get_data(as_text=True))
        r = self.post(f"/postings/{self.p1['id']}/score", {"fit": "9", "decision": "apply"})
        self.assertEqual(r.status_code, 303)                         # plain form: back with a flash
        self.assertIn("Not saved", self.html("/postings"))
        self.assertIsNone(self.repo.get("postings", self.p1["id"])["fit"])
        self.assertEqual(self.post("/postings/999/score", {"fit": "3", "decision": "apply"}).status_code, 404)

    def test_bulk_skip(self):
        r = self.post("/postings/skip", {"ids": [str(self.p1["id"]), str(self.p2["id"])], "reason": "wrong domain"})
        self.assertEqual(r.status_code, 303)
        for pid in (self.p1["id"], self.p2["id"]):
            row = self.repo.get("postings", pid)
            self.assertEqual(row["status"], "skipped")
            self.assertIn(": SKIP (bulk): wrong domain", row["notes"])
        self.assertEqual(self.repo.get("postings", self.p3["id"])["status"], "ready")
        self.post("/postings/skip", {"ids": [str(self.p3["id"]), "999"]})   # all or nothing
        self.assertEqual(self.repo.get("postings", self.p3["id"])["status"], "ready")

    def test_detail_page(self):
        html = self.html(f"/postings/{self.p1['id']}")
        self.assertIn("Decision</h2>", html)
        self.assertNotIn("data-swap", html.split("Decision</h2>")[1])   # plain post on the detail page
        self.assertEqual(self.get("/postings/999").status_code, 404)


class WageLensPageTest(PageTest):
    def setUp(self):
        super().setUp()
        from test_campaign import seed_wages
        seed_wages(self.repo.db_path)
        self.seattle = self.repo.create("postings", {"employer_id": self.acme["id"], "title": "Seattle TPM",
                                                     "location": "Seattle, Washington, USA", "fit": 4})

    def test_postings_row_shows_wage_and_gate(self):
        h = self.html("/postings")
        row = re.search(r'<tbody id="posting-%d".*?</tbody>' % self.seattle["id"], h, re.S).group(0)
        self.assertIn("L2 ≥ $108.3K", row)
        self.assertIn("2 entries", row)
        self.assertIn("Sponsors", row)

    def test_postings_default_sort_found_then_fit_then_l4(self):
        h = self.html("/postings")
        pos = [h.index('id="posting-%d"' % x["id"]) for x in (self.seattle, self.p2, self.p1, self.p3)]
        self.assertEqual(pos, sorted(pos))        # fit 4, fit 3, unscored (all found), then the ready one

    def test_posting_detail_five_parts(self):
        h = self.html("/postings/%d" % self.seattle["id"])
        heads = re.findall(r"<h2[^>]*>(.*?)</h2>", h, re.S)
        wanted = ["Summary", "Fit", "Sponsor and wage", "Decision", "Next action"]
        self.assertEqual([x for x in heads if x.strip() in wanted], wanted)
        self.assertIn("Level IV", h)

    def test_posting_unknown_area_message(self):
        h = self.html("/postings/%d" % self.p2["id"])
        self.assertIn("Worksite area unknown: check the wage table", h)

    def test_employer_page_shows_gate_badge(self):
        h = self.html("/employers/%d" % self.zeta["id"])
        self.assertIn("badge-gate", h)

    def test_gate_fail_badge_copy(self):
        p = self.repo.create("postings", {"employer_id": self.acme["id"], "title": "Cleared role",
                                          "notes": "SKIP (gate): clearance required"})
        h = self.html("/postings/%d" % p["id"])
        self.assertIn("Gate fail", h)
        self.assertNotIn("Gate failed", h)

    def test_fragment_after_scoring_keeps_wage(self):
        r = self.post("/postings/%d/score" % self.seattle["id"],
                      {"fit": "5", "decision": "apply"}, fragment=True)
        self.assertIn("L2 ≥ $108.3K", r.get_data(as_text=True))


class PipelineTest(PageTest):
    def test_board_and_empty_state(self):
        html = self.html("/pipeline")
        self.assertIn(f'id="app-{self.app_row["id"]}"', html)
        self.assertIn("Chase recruiter", html)
        self.assertIn("2 days overdue", html)
        self.repo.delete("applications", self.app_row["id"])
        self.assertIn("No applications yet", self.html("/pipeline"))

    def test_pipeline_shows_pace(self):
        html = self.html("/pipeline")
        self.assertIn("This week: 1/6 applications · 0/4 outreach", html)   # app_row was applied today
        self.repo.delete("applications", self.app_row["id"])
        self.assertIn("This week: 0/6 applications · 0/4 outreach", self.html("/pipeline"))

    def test_move_stage_and_edit(self):
        aid = self.app_row["id"]
        r = self.post(f"/pipeline/{aid}/stage", {"stage": "hm_screen"})
        self.assertEqual(r.status_code, 303)
        self.assertTrue(r.headers["Location"].endswith(f"/pipeline#app-{aid}"))
        self.assertEqual(self.repo.get("applications", aid)["stage"], "hm_screen")
        r = self.post(f"/pipeline/{aid}", {"stage": "hm_screen", "sponsor_confirmed": ["0", "1"], "soc": "15-2051",
                                           "wage_level": "III", "fee_payer": "Employer", "base_offer": "150000",
                                           "next_action": "Send thank-you", "next_date": iso(3), "notes": ""})
        self.assertEqual(r.status_code, 303)
        row = self.repo.get("applications", aid)
        self.assertEqual((row["sponsor_confirmed"], row["soc"], row["wage_level"], row["base_offer"]),
                         (1, "15-2051", "III", 150000))
        self.post(f"/pipeline/{aid}", {"sponsor_confirmed": "0"})       # unticked box clears it
        self.assertEqual(self.repo.get("applications", aid)["sponsor_confirmed"], 0)
        self.post(f"/pipeline/{aid}/stage", {"stage": "lost"})          # not a stage
        self.assertEqual(self.repo.get("applications", aid)["stage"], "hm_screen")
        self.post(f"/pipeline/{aid}/stage", {"stage": "rejected"})
        html = self.html("/pipeline")
        self.assertIn('aria-labelledby="closed-h"', html)
        self.assertIn("Rejected", html)


class EmployersTest(PageTest):
    def test_sorting_is_whitelisted_and_empties_last(self):
        self.repo.create("employers", {"name": "Nulls Inc"})
        names = lambda html: re.findall(r'<td class="cell-main"><a href="/employers/\d+">([^<]+)</a>', html)
        self.assertEqual(names(self.html("/employers")), ["Acme", "Zeta", "Nulls Inc"])
        self.assertEqual(names(self.html("/employers?sort=priority&dir=desc")), ["Zeta", "Acme", "Nulls Inc"])
        self.assertEqual(names(self.html("/employers?sort=h1b&dir=desc")), ["Zeta", "Acme", "Nulls Inc"])
        self.assertEqual(names(self.html("/employers?sort=restrictions")), ["Zeta", "Acme", "Nulls Inc"])
        self.assertEqual(names(self.html("/employers?sort=name;DROP TABLE employers")), ["Acme", "Zeta", "Nulls Inc"])
        self.assertEqual(names(self.html("/employers?verdict=AVOID")), ["Zeta"])
        self.assertIn('aria-sort="descending"', self.html("/employers?sort=h1b&dir=desc"))

    def test_detail_and_edit(self):
        self.repo.create("contacts", {"name": "Priya", "employer_id": self.acme["id"], "relation": "alumni"})
        html = self.html(f"/employers/{self.acme['id']}")
        for text in ("<h1>Acme</h1>", "Data Analyst", "Infra TPM", "Priya", "Alumni"):
            self.assertIn(text, html)
        self.assertNotIn("Gov PM", html)
        r = self.post(f"/employers/{self.acme['id']}", {"verdict": "LIKELY", "priority": "2", "track": "1",
                                                        "restrictions": "", "notes": "Recruiter said yes"})
        self.assertEqual(r.status_code, 303)
        row = self.repo.get("employers", self.acme["id"])
        self.assertEqual((row["verdict"], row["priority"], row["notes"]), ("LIKELY", 2, "Recruiter said yes"))
        self.post(f"/employers/{self.acme['id']}", {"verdict": "MAYBE"})
        self.assertEqual(self.repo.get("employers", self.acme["id"])["verdict"], "LIKELY")
        self.post(f"/employers/{self.acme['id']}", {"name": "Renamed"})   # not an editable field here
        self.assertEqual(self.repo.get("employers", self.acme["id"])["name"], "Acme")
        self.assertEqual(self.get("/employers/999").status_code, 404)


class PlanTest(PageTest):
    def test_groups_and_filters(self):
        html = self.html("/plan")
        self.assertIn("Overdue", html)
        self.assertIn("Later", html)
        self.assertNotIn("Old finished", html)
        self.assertIn("Old finished", self.html("/plan?show=done"))
        self.assertIn("Old finished", self.html("/plan?show=all"))

    def test_add_task_and_mark_done(self):
        r = self.post("/plan", {"title": "Email DSO about cap-gap", "due": iso(2), "owner": "Jordan Example",
                                "track": "Safety", "notes": "", "source": "web"})
        self.assertEqual(r.status_code, 303)
        row = self.repo.list("tasks", {"title": "Email DSO about cap-gap"})[0]
        self.assertEqual((row["status"], row["track"]), ("todo", "Safety"))
        r = self.post(f"/plan/{row['id']}/status", {"status": "done"}, fragment=True)
        body = r.get_data(as_text=True)
        self.assertTrue(body.lstrip().startswith(f'<tr id="task-{row["id"]}"'))
        self.assertIn("Reopen", body)
        self.assertEqual(self.repo.get("tasks", row["id"])["status"], "done")
        self.post("/plan", {"title": ""})                                  # required
        self.post("/plan", {"title": "Bad date", "due": "next week"})
        self.assertEqual(self.repo.count("tasks", {"title": "Bad date"}), 0)
        self.assertIn("Not saved", self.html("/plan"))


class SupportingPagesTest(PageTest):
    """People, Evidence, Stories and Wages."""

    def setUp(self):
        super().setUp()
        self.ann = self.repo.create("contacts", {"name": "Ann Lee", "employer_id": self.acme["id"],
                                                 "relation": "alumni", "status": "asked"})
        self.claim = self.repo.create("claims", {"claim": "Led 12-site rollout", "source": "Resume 2024",
                                                 "status": "pending"})
        self.story = self.repo.create("stories", {"title": "Vendor escalation"})
        self.repo.create("claims", {"claim": "MBA 2019", "source": "Diploma", "status": "verified"})

    def empty_html(self, path):
        with tempfile.TemporaryDirectory() as d:
            d = pathlib.Path(d)
            r = repo.Repo(d / "e.db", sent_dir=d / "sent")
            r.init()
            app = create_app(db_path=r.db_path, testing=True, port=5057, sent_dir=d / "sent", out_dir=d / "out")
            resp = app.test_client().get(path, base_url=BASE)
            self.assertEqual(resp.status_code, 200, path)
            return resp.get_data(as_text=True)

    def test_empty_states_say_what_to_do(self):
        self.assertIn("No contacts yet", self.empty_html("/people"))
        self.assertIn("No claims yet", self.empty_html("/evidence"))
        self.assertIn("No stories yet", self.empty_html("/stories"))
        self.assertIn("Enter a SOC code", self.empty_html("/wages"))

    def test_people_pages_render(self):
        self.assertIn("Ann Lee", self.html("/people"))
        self.assertIn("Ann Lee", self.html(f"/people/{self.ann['id']}"))
        self.assertEqual(self.get("/people/9999").status_code, 404)

    def test_add_and_edit_contact(self):
        r = self.post("/people", {"name": "Bo Chen", "relation": "recruiter", "employer_id": str(self.acme["id"])})
        self.assertEqual(r.status_code, 303)
        row = self.repo.list("contacts", {"name": "Bo Chen"})[0]
        self.assertEqual(row["status"], "to_contact")
        r = self.post(f"/people/{row['id']}", {"status": "replied", "notes": "Warm", "next_date": iso(3)})
        self.assertEqual(r.status_code, 303)
        row = self.repo.get("contacts", row["id"])
        self.assertEqual((row["status"], row["notes"], row["next_date"]), ("replied", "Warm", iso(3)))

    def test_log_interaction_updates_last_contact(self):
        r = self.post(f"/people/{self.ann['id']}/log", {"date": "2026-11-20", "kind": "call",
                                                        "summary": "Asked for a referral", "next_date": iso(5)})
        self.assertEqual(r.status_code, 303)
        rows = self.repo.list("interactions", {"contact_id": self.ann["id"]})
        self.assertEqual([(x["kind"], x["date"]) for x in rows], [("call", "2026-11-20")])
        c = self.repo.get("contacts", self.ann["id"])
        self.assertEqual((c["last_contact"], c["next_date"]), ("2026-11-20", iso(5)))
        self.assertIn("Asked for a referral", self.html(f"/people/{self.ann['id']}"))
        self.post(f"/people/{self.ann['id']}/log", {"date": "2026-11-21", "kind": "email", "summary": "x"})
        c = self.repo.get("contacts", self.ann["id"])
        self.assertEqual((c["last_contact"], c["next_date"]), ("2026-11-21", iso(5)))   # follow-up kept

    def test_log_interaction_bad_next_date_writes_nothing(self):
        r = self.post(f"/people/{self.ann['id']}/log", {"date": "2026-11-20", "kind": "call", "summary": "x",
                                                        "next_date": "soon"})
        self.assertEqual(r.status_code, 303)       # the app turns a RepoError on a form post into flash + redirect
        self.assertIn("Not saved", self.html(f"/people/{self.ann['id']}"))
        self.assertEqual(self.repo.count("interactions", {"contact_id": self.ann["id"]}), 0)
        self.assertIsNone(self.repo.get("contacts", self.ann["id"])["last_contact"])

    def test_claims_filter_add_and_status(self):
        html = self.html("/evidence")
        self.assertIn("Led 12-site rollout", html)
        self.assertIn("MBA 2019", html)
        only = self.html("/evidence?status=pending")
        self.assertIn("Led 12-site rollout", only)
        self.assertNotIn("MBA 2019", only)
        r = self.post("/evidence", {"claim": "Cut cost 20%", "source": "Q3 report", "status": "candidate_stated"})
        self.assertEqual(r.status_code, 303)
        self.assertEqual(self.repo.list("claims", {"claim": "Cut cost 20%"})[0]["status"], "candidate_stated")
        r = self.post(f"/evidence/{self.claim['id']}/status", {"status": "verified", "verifier": "HR letter"})
        self.assertEqual(r.status_code, 303)
        self.assertEqual(self.repo.get("claims", self.claim["id"])["status"], "verified")

    def test_claim_add_requires_source(self):
        r = self.post("/evidence", {"claim": "Managed 200 people", "source": "  ", "status": "verified"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("Add the source", r.get_data(as_text=True))
        self.assertEqual(self.repo.count("claims", {"claim": "Managed 200 people"}), 0)
        self.assertEqual(self.post("/evidence", {"claim": "No field"}).status_code, 400)

    def test_stories_add_edit_and_status(self):
        self.assertIn("Vendor escalation", self.html("/stories"))
        r = self.post("/stories", {"title": "Outage at 2am"})
        self.assertEqual(r.status_code, 303)
        row = self.repo.list("stories", {"title": "Outage at 2am"})[0]
        self.assertEqual(row["status"], "skeleton")
        self.assertIn("Outage at 2am", self.html(f"/stories/{row['id']}"))
        r = self.post(f"/stories/{row['id']}", {"situation": "S", "task": "T", "action": "A", "result": "R",
                                                "status": "draft", "competencies": "Ownership", "gaps": "Need a number"})
        self.assertEqual(r.status_code, 303)
        row = self.repo.get("stories", row["id"])
        self.assertEqual((row["situation"], row["result"], row["status"]), ("S", "R", "draft"))
        self.assertEqual(self.get("/stories/9999").status_code, 404)

    def test_wages_lookup_shows_entries(self):
        with self.repo.connect() as con:
            con.execute("INSERT INTO wages (area, area_name, soc, level1, level2, level3, level4) "
                        "VALUES ('A1', 'Seattle-Bellevue, WA', '15-2051', 90000, 110000, 130000, 150000)")
        html = self.html("/wages?soc=15-2051&area=Seattle")
        self.assertIn("Level IV", html)
        self.assertIn("4 entries", html)
        self.assertIn("1 entry", html)
        self.assertIn("$150.0K", html)
        self.assertIn("No wage rows", self.html("/wages?soc=99-9999"))

    def test_posts_without_csrf_are_refused(self):
        for path in ("/people", f"/people/{self.ann['id']}", f"/people/{self.ann['id']}/log", "/evidence",
                     f"/evidence/{self.claim['id']}/status", "/stories", f"/stories/{self.story['id']}"):
            self.assertEqual(self.post(path, {"name": "x"}, csrf=False).status_code, 400, path)
        self.assertEqual(self.repo.count("contacts"), 1)


class SettingsPageTest(PageTest):
    def test_settings_shows_weekly_targets_read_only(self):
        html = self.html("/settings")
        self.assertIn("6 applications and 4 outreach a week", html)
        self.assertIn("settings.yaml", html)


class ApiScoringTest(PageTest):
    def api(self, path, body, token=True):
        h = {"Authorization": f"Bearer {self.app.config['API_TOKEN']}"} if token else {}
        return self.client.post(path, json=body, headers=h, base_url=BASE)

    def test_score_and_skip_over_the_api(self):
        r = self.api(f"/api/v1/postings/{self.p1['id']}/score", {"fit": 3, "decision": "stretch", "reason": "gap: budget"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual((r.get_json()["data"]["fit"], r.get_json()["data"]["status"]), (3, "tailoring"))
        r = self.api(f"/api/v1/postings/{self.p1['id']}/score", {"fit": 3, "decision": "maybe"})
        self.assertEqual((r.status_code, r.get_json()["error"]["code"]), (400, "validation"))
        r = self.api("/api/v1/postings/skip", {"ids": [self.p2["id"]], "reason": "domain"})
        self.assertEqual(r.get_json()["data"], {"skipped": 1})
        self.assertEqual(self.api("/api/v1/postings/skip", {"ids": "1"}).status_code, 400)
        self.assertEqual(self.api("/api/v1/postings/skip", {"ids": [1]}, token=False).status_code, 401)
        paths = [e["path"] for e in self.client.get("/api/v1", base_url=BASE, headers={
            "Authorization": f"Bearer {self.app.config['API_TOKEN']}"}).get_json()["data"]["endpoints"]]
        self.assertIn("/api/v1/postings/<id>/score", paths)


class WriteGuardTest(PageTest):
    WRITES = [
        ("/postings/{p1}/score", {"fit": "4", "decision": "apply"}),
        ("/postings/skip", {"ids": "{p1}"}),
        ("/pipeline/{app}/stage", {"stage": "loop"}),
        ("/pipeline/{app}", {"next_action": "x"}),
        ("/employers/{acme}", {"verdict": "AVOID"}),
        ("/plan", {"title": "Injected"}),
        ("/plan/{task}/status", {"status": "done"}),
    ]

    def _fill(self, text):
        return text.format(p1=self.p1["id"], app=self.app_row["id"], acme=self.acme["id"], task=self.task["id"])

    def snapshot(self):
        return [self.repo.list(t) for t in ("postings", "applications", "employers", "tasks")]

    def test_csrf_enforced_on_every_page_write(self):
        before = self.snapshot()
        self.token()   # a session exists, but the request does not carry its token
        for path, data in self.WRITES:
            path, data = self._fill(path), {k: self._fill(v) for k, v in data.items()}
            with self.subTest(path=path):
                self.assertEqual(self.post(path, data, csrf=False).status_code, 400)
                self.assertEqual(self.post(path, {**data, "csrf_token": "forged"}, csrf=False).status_code, 400)
                r = self.client.post(path, data={**data, "csrf_token": self.token()}, base_url=BASE,
                                     headers={"Origin": "http://evil.example"})
                self.assertEqual(r.status_code, 403)
        self.assertEqual(self.snapshot(), before)

    def test_csrf_failure_on_fetch_is_a_fragment(self):
        self.token()
        r = self.client.post(f"/plan/{self.task['id']}/status", data={"status": "done"}, base_url=BASE,
                             headers={"X-Fragment": "1"})
        self.assertEqual((r.status_code, r.headers.get("X-Fragment")), (400, "1"))
        self.assertIn('class="form-error"', r.get_data(as_text=True))

    def test_next_redirect_stays_on_site(self):
        for bad in ("//evil.example/x", "https://evil.example/", "/\\evil.example", "javascript:alert(1)"):
            with self.subTest(next=bad):
                r = self.post("/plan", {"title": f"t {bad}", "next": bad})
                self.assertEqual(r.headers["Location"], "/plan#task-" + str(self.repo.list("tasks", {"title": f"t {bad}"})[0]["id"]))
        r = self.post("/plan", {"title": "kept", "next": "/plan?show=all"})
        self.assertEqual(r.headers["Location"], "/plan?show=all")


if __name__ == "__main__":
    unittest.main()
