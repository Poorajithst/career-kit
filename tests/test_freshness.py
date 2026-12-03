#!/usr/bin/env python3
"""Tests for posting freshness: the `posted` date (when the employer posted it) beside `found` (when it was recorded),
the date controls on Today and Postings, and the sweep saving the post date from each feed.

Run from career/:  python3 -m unittest discover -s tracker -p 'test_*.py'
"""
import datetime as dt
import importlib
import os
import pathlib
import re
import sqlite3
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import _root  # noqa: E402,F401  (engine/ on sys.path)

import repo  # noqa: E402
from test_daily import DailyPageTest  # noqa: E402
from web import freshness  # noqa: E402

TODAY = dt.date(2026, 11, 29)


def days_ago(n, today=None) -> str:
    return ((today or dt.date.today()) - dt.timedelta(days=n)).isoformat()


class HelpersTest(unittest.TestCase):
    def test_ago_words(self):
        self.assertEqual(freshness.ago("2026-11-29", TODAY), "today")
        self.assertEqual(freshness.ago("2026-11-28", TODAY), "1 day ago")
        self.assertEqual(freshness.ago("2026-11-26", TODAY), "3 days ago")
        self.assertEqual(freshness.ago(None, TODAY), "")
        self.assertEqual(freshness.ago("not a date", TODAY), "")

    def test_clean_age_and_sort(self):
        self.assertEqual([freshness.clean_age(v) for v in ("2", "7", "30", "", "5", "x", None)],
                         ["2", "7", "30", "", "", "", ""])
        self.assertEqual([freshness.clean_sort(v) for v in ("fit", "posted", "found", "bogus", None)],
                         ["fit", "posted", "found", "fit", "fit"])

    def test_within_uses_the_chosen_date_and_drops_unknown(self):
        p = {"posted": "2026-11-27", "found": "2026-11-29"}
        self.assertTrue(freshness.within(p, "posted", "2", TODAY))
        self.assertFalse(freshness.within({**p, "posted": "2026-11-26"}, "posted", "2", TODAY))
        self.assertFalse(freshness.within({**p, "posted": None}, "posted", "30", TODAY))   # unknown never "fresh"
        self.assertTrue(freshness.within({**p, "posted": None}, "posted", "", TODAY))      # Any keeps it
        self.assertTrue(freshness.within({**p, "posted": None}, "found", "2", TODAY))

    def test_newest_first_unknown_last(self):
        rows = [{"id": 1, "posted": None}, {"id": 2, "posted": "2026-11-20"}, {"id": 3, "posted": "2026-11-27"},
                {"id": 4, "posted": ""}]
        self.assertEqual([r["id"] for r in freshness.newest(rows, "posted")], [3, 2, 4, 1])


class SchemaTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = pathlib.Path(self.tmp.name) / "old.db"

    def tearDown(self):
        self.tmp.cleanup()

    def test_init_adds_posted_to_an_old_database_and_keeps_rows(self):
        con = sqlite3.connect(self.db)
        con.executescript("CREATE TABLE employers (id INTEGER PRIMARY KEY, name TEXT NOT NULL);"
                          "CREATE TABLE postings (id INTEGER PRIMARY KEY, employer_id INTEGER NOT NULL, "
                          "title TEXT NOT NULL, found TEXT, notes TEXT);"
                          "INSERT INTO employers VALUES (1, 'Acme'); INSERT INTO postings VALUES (1, 1, 'Old', '2026-11-01', '');")
        con.commit()
        con.close()
        r = repo.Repo(self.db)
        r.init()
        r.init()                                                        # twice: no duplicate-column error
        cols = [row[1] for row in sqlite3.connect(self.db).execute("PRAGMA table_info(postings)")]
        self.assertIn("posted", cols)
        self.assertEqual(sqlite3.connect(self.db).execute("SELECT title FROM postings").fetchone()[0], "Old")

    def test_posted_is_validated_as_a_date(self):
        r = repo.Repo(self.db)
        r.init()
        emp = r.create("employers", {"name": "Acme"})
        p = r.create("postings", {"employer_id": emp["id"], "title": "T", "posted": "2026-11-26"})
        self.assertEqual(r.get("postings", p["id"])["posted"], "2026-11-26")
        with self.assertRaises(repo.ValidationError):
            r.create("postings", {"employer_id": emp["id"], "title": "T2", "posted": "3 days ago"})


class SweepPostedTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["CT_DB"] = str(pathlib.Path(self.tmp.name) / "t.db")
        import ct
        self.ct = importlib.reload(ct)
        self.ct.init()
        import sweep
        self.sweep = importlib.reload(sweep)

    def tearDown(self):
        os.environ.pop("CT_DB", None)
        self.tmp.cleanup()

    def test_feed_post_dates_parse(self):
        s = self.sweep
        self.assertEqual(s.iso_date("2026-11-26T10:00:00-05:00"), "2026-11-26")
        self.assertEqual(s.iso_date(1795000000000), dt.datetime.fromtimestamp(1795000000).date().isoformat())
        self.assertEqual(s.iso_date("November 25, 2026"), "2026-11-25")
        self.assertIsNone(s.iso_date(None))
        self.assertIsNone(s.iso_date("garbage"))
        self.assertEqual(s.workday_date("Posted Today", TODAY), "2026-11-29")
        self.assertEqual(s.workday_date("Posted Yesterday", TODAY), "2026-11-28")
        self.assertEqual(s.workday_date("Posted 4 Days Ago", TODAY), "2026-11-25")
        self.assertIsNone(s.workday_date("Posted 30+ Days Ago", TODAY))   # exact day unknown
        self.assertIsNone(s.workday_date("", TODAY))

    def test_sweep_saves_posted_and_accepts_three_field_hits(self):
        cfg = {"titles_include": ["program manager"], "titles_exclude": [], "relevance_terms": ["security"], "min_relevance": 1,
               "sources": [{"employer": "Acme", "kind": "fake"}]}
        hits = [("Security Program Manager", "u1", "Boston, MA", "2026-11-26"),
                ("Security Program Manager II", "u2", "Austin, TX")]
        self.assertIn("added 2", self.sweep.sweep(cfg, fetchers={"fake": lambda src: iter(hits)}))
        con = sqlite3.connect(os.environ["CT_DB"])
        self.assertEqual(dict(con.execute("SELECT url, posted FROM postings")), {"u1": "2026-11-26", "u2": None})


class TodayDatesTest(DailyPageTest):
    def setUp(self):
        super().setUp()
        self.pdf("Me_Resume.pdf")
        self.posting("Role Old", fit=5, url="https://jobs.example/a", posted=days_ago(20), found=days_ago(1))
        self.posting("Role Fresh", fit=4, url="https://jobs.example/b", posted=days_ago(1), found=days_ago(10))
        self.posting("Role Unknown", fit=4, url="https://jobs.example/c", found=days_ago(0))

    def order(self, path):
        return re.findall(r'<h3 class="role-title">Role (\w+)</h3>', self.html(path))

    def test_default_order_is_still_best_fit(self):
        self.assertEqual(self.order("/"), ["Old", "Unknown", "Fresh"])   # fit, then newest found (unchanged)

    def test_card_shows_posted_ago_and_found(self):
        page = self.html("/")
        self.assertIn("Posted 1 day ago", page)
        self.assertIn("Posted 20 days ago", page)
        self.assertIn("Posted date unknown", page)
        self.assertIn("Found ", page)

    def test_sort_newest_posted_unknown_last(self):
        self.assertEqual(self.order("/?sort=posted"), ["Fresh", "Old", "Unknown"])

    def test_sort_newest_found(self):
        self.assertEqual(self.order("/?sort=found"), ["Unknown", "Old", "Fresh"])

    def test_age_filter_on_posted(self):
        self.assertEqual(self.order("/?age=2"), ["Fresh"])
        self.assertEqual(self.order("/?sort=posted&age=30"), ["Fresh", "Old"])

    def test_age_filter_follows_found_sort(self):
        self.assertEqual(self.order("/?sort=found&age=2"), ["Unknown", "Old"])

    def test_bad_params_fall_back(self):
        self.assertEqual(self.order("/?sort=evil&age=999"), ["Old", "Unknown", "Fresh"])

    def test_controls_mark_the_current_choice(self):
        page = self.html("/?sort=posted&age=7")
        self.assertRegex(page, r'<a [^>]*href="/\?sort=posted&amp;age=7"[^>]*aria-current="true"')
        self.assertIn("Newest posted", page)
        self.assertIn("48 h", page)
        self.assertIn('href="/?sort=found&amp;age=7"', page)            # switching sort keeps the age

    def test_empty_filter_message(self):
        self.assertNotIn("No roles posted in this window", self.html("/?age=2"))
        self.repo.update("postings", 2, {"posted": days_ago(9)})
        self.assertIn("No roles posted in this window", self.html("/?age=2"))


class PostingsDatesTest(DailyPageTest):
    def setUp(self):
        super().setUp()
        self.posting("Post Old", fit=3, url="https://jobs.example/a", posted=days_ago(20), found=days_ago(1))
        self.posting("Post Fresh", fit=4, url="https://jobs.example/b", posted=days_ago(1), found=days_ago(10))
        self.posting("Post Unknown", fit=5, url="https://jobs.example/c", found=days_ago(0))

    def titles(self, path):
        return re.findall(r'class="posting-title"><a [^>]*>Post (\w+)<span', self.html(path))

    def test_sort_newest_posted(self):
        self.assertEqual(self.titles("/postings?sort=posted"), ["Fresh", "Old", "Unknown"])

    def test_age_filter(self):
        self.assertEqual(self.titles("/postings?age=7"), ["Fresh"])
        self.assertEqual(self.titles("/postings?sort=newest&age=2"), ["Unknown", "Old"])   # newest found -> found date

    def test_posted_shown_and_control_present(self):
        page = self.html("/postings")
        self.assertIn(">Posted<", page)
        self.assertIn('name="age"', page)
        self.assertIn("Newest posted", page)


if __name__ == "__main__":
    unittest.main()
