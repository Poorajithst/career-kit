#!/usr/bin/env python3
"""Tests for the Recommended mark on Today cards: fit 4+, a proven sponsor, a tailored resume PDF, and a post date
seen on a live board. Recommended cards lead their fit group and the header counts them.

Run from career/:  python3 -m unittest discover -s tracker -p 'test_*.py'
"""
import datetime as dt
import pathlib
import re
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import _root  # noqa: E402,F401  (engine/ on sys.path)

from test_daily import DailyPageTest  # noqa: E402

RECENT = (dt.date.today() - dt.timedelta(days=3)).isoformat()


class RecommendedTest(DailyPageTest):
    def setUp(self):
        super().setUp()
        self.pdf("Me_Resume.pdf")
        self.pdf("Me_Resume_Data_Analyst.pdf")

    def card(self, page, title):
        m = re.search(r'<article class="role-card[^"]*"[^>]*>(?:(?!</article>).)*?' + re.escape(title) + r'.*?</article>',
                      page, re.S)
        self.assertIsNotNone(m, title)
        return m.group(0)

    def rec(self, title, **kw):
        data = {"fit": 4, "variant": "data-analyst", "posted": RECENT, "url": f"https://jobs.example/{title}", **kw}
        return self.posting(title, **data)

    def test_qualifying_card_is_marked(self):
        self.rec("Role Good")
        card = self.card(self.html(), "Role Good")
        self.assertIn("is-recommended", card)
        self.assertIn("Recommended", card)
        self.assertIn("resume ready", card)

    def test_each_missing_condition_drops_the_mark(self):
        self.rec("Role Fit3", fit=3)
        self.rec("Role NoDate", posted=None)
        self.rec("Role Master", variant=None)                               # master resume only
        other = self.repo.create("employers", {"name": "Maybe Co", "verdict": "LIKELY"})
        self.rec("Role Likely", employer_id=other["id"])
        page = self.html()
        for title in ("Role Fit3", "Role NoDate", "Role Master", "Role Likely"):
            self.assertNotIn("is-recommended", self.card(page, title), title)

    def test_recommended_leads_its_fit_group_and_header_counts(self):
        self.rec("Role Plain", posted=None, found=dt.date.today().isoformat())   # newer found, not recommended
        self.rec("Role Pick", found=(dt.date.today() - dt.timedelta(days=5)).isoformat())
        self.rec("Role Top", fit=5, posted=None)                                 # fit still wins
        page = self.html()
        self.assertEqual(re.findall(r'<h3 class="role-title">Role (\w+)</h3>', page), ["Top", "Pick", "Plain"])
        self.assertIn("1 recommended", page)

    def test_date_sorts_ignore_the_mark(self):
        self.rec("Role Pick", posted=(dt.date.today() - dt.timedelta(days=9)).isoformat())
        self.rec("Role Newer", posted=dt.date.today().isoformat(), variant=None)
        page = self.html("/?sort=posted")
        self.assertEqual(re.findall(r'<h3 class="role-title">Role (\w+)</h3>', page), ["Newer", "Pick"])


if __name__ == "__main__":
    unittest.main()
