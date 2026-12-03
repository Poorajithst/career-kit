"""fetch_ashby: reads the public Ashby job-board API (no network in tests)."""
import pathlib
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import _root  # noqa: E402,F401

import sweep  # noqa: E402

BOARD = {"jobs": [
    {"title": "Senior Data Analyst", "jobUrl": "https://jobs.ashbyhq.com/acme-analytics/1",
     "location": "San Francisco", "publishedAt": "2026-11-20T10:00:00.000+00:00", "isListed": True},
    {"title": "Hidden Analytics Role", "jobUrl": "https://jobs.ashbyhq.com/acme-analytics/2",
     "location": "Remote", "publishedAt": "2026-11-21T10:00:00.000+00:00", "isListed": False},
    {"title": "Data Analyst", "jobUrl": "https://jobs.ashbyhq.com/acme-analytics/3",
     "location": None, "publishedAt": None},
]}


class FetchAshbyTest(unittest.TestCase):
    def test_yields_listed_jobs_with_url_location_and_date(self):
        with mock.patch.object(sweep, "http_json", return_value=BOARD) as http:
            hits = list(sweep.fetch_ashby({"board": "acme-analytics"}))
        http.assert_called_once_with("https://api.ashbyhq.com/posting-api/job-board/acme-analytics")
        self.assertEqual(hits[0], ("Senior Data Analyst", "https://jobs.ashbyhq.com/acme-analytics/1",
                                   "San Francisco", "2026-11-20"))
        self.assertEqual([h[1] for h in hits], ["https://jobs.ashbyhq.com/acme-analytics/1", "https://jobs.ashbyhq.com/acme-analytics/3"])
        self.assertEqual(hits[1][2:], ("", None))

    def test_registered_as_a_kind(self):
        self.assertIs(sweep.FETCHERS["ashby"], sweep.fetch_ashby)


if __name__ == "__main__":
    unittest.main()
