"""is_us: US and non-US location strings, and the per-source min_relevance override."""
import pathlib
import sqlite3
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import _root  # noqa: E402,F401
from _persona import FIXTURES  # noqa: E402

import pack  # noqa: E402
import sweep  # noqa: E402

PACK = pack.load(FIXTURES / "persona" / "me" / "pack.yaml")
CFG = {"min_relevance": 1}


def _db():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript((pathlib.Path(__file__).resolve().parent.parent / "engine" / "schema.sql").read_text())
    return con


def _run(source):
    fake = lambda src: [("Data Analyst", "https://x/1", "Boston, MA"),                      # zero relevance
                        ("Data Analyst, Demand Forecasting", "https://x/2", "Boston, MA"),   # relevance 1
                        ("Data Analyst Intern", "https://x/3", "Boston, MA")]                # excluded
    report = sweep.sweep(dict(CFG, sources=[source]), PACK, dry_run=True, fetchers={"fake": fake}, connect=_db)
    return [line for line in report.splitlines() if "  new" in line]


class IsUsTest(unittest.TestCase):
    US = [
        "Boston, Massachusetts",
        "Mountain View, California; San Francisco, California",
        "Stamford, Connecticut",
        "US - Hybrid",
        "New York, New York",
        "Seattle, WA",                 # abbreviation (already worked)
        "United States",
        "Remote",
        "2 Locations",                 # Workday multi-location; kept as US on purpose
        "Remote (US)",
        "Irving Texas United States",
        "Washington, District of Columbia",
    ]
    NOT_US = [
        "London, Dublin",
        "Toronto",
        "Auckland, New Zealand",
        "Sydney, Australia",
        "Bengaluru, Karnataka, India",
        "Campus-based, Singapore",     # 'us' inside a word is not 'US'
        "UK | England | Remote",       # 'remote' with a foreign country is not US
        "Remote - Canada",
        "India - Remote",
        "Remote Malaysia",
        "Remote, Philippines",
        "Remote - Costa Rica",
        "",
        None,
    ]

    def test_us_locations(self):
        for loc in self.US:
            with self.subTest(loc=loc):
                self.assertTrue(sweep.is_us(loc))

    def test_non_us_locations(self):
        for loc in self.NOT_US:
            with self.subTest(loc=loc):
                self.assertFalse(sweep.is_us(loc))


class PerSourceMinRelevanceTest(unittest.TestCase):
    def test_default_drops_zero_relevance_titles(self):
        new = _run({"employer": "Acme Analytics", "kind": "fake"})
        self.assertEqual(len(new), 1)
        self.assertIn("Data Analyst, Demand Forecasting", new[0])

    def test_source_override_keeps_any_matching_title_but_still_excludes(self):
        new = _run({"employer": "Acme Analytics", "kind": "fake", "min_relevance": 0})
        self.assertEqual(len(new), 2)
        self.assertFalse(any("Intern" in line for line in new))


if __name__ == "__main__":
    unittest.main()
