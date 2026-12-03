import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _root  # noqa: E402,F401
from _persona import FIXTURES  # noqa: E402

import ct  # noqa: E402
import pack  # noqa: E402
import sweep  # noqa: E402

A = pack.load(FIXTURES / "persona" / "me" / "pack.yaml")
B = pack.load(FIXTURES / "persona_b" / "me" / "pack.yaml")
U1, U2, U3, U4 = "https://x/1", "https://x/2", "https://x/3", "https://x/4"
HITS = [("Senior Data Analyst", U1, "Springfield, IL"),
        ("Registered Nurse - Intensive Care", U2, "Boston, MA"),
        ("Data Analyst Intern", U3, "Austin, TX"),
        ("Data Analyst", U4, "London, UK")]


class SweepPackTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["CT_DB"] = str(Path(self.tmp.name) / "t.db")
        import importlib
        importlib.reload(ct).init()
        self.sweep = importlib.reload(sweep)

    def tearDown(self):
        os.environ.pop("CT_DB", None)
        self.tmp.cleanup()

    def run_sweep(self, pk, cfg=None, hits=HITS):
        cfg = cfg or {"sources": [{"employer": "Acme", "kind": "fake"}]}
        return self.sweep.sweep(cfg, pk, dry_run=True, fetchers={"fake": lambda src: iter(hits)})

    def test_persona_a_keeps_only_the_data_analyst(self):
        out = self.run_sweep(A)
        self.assertIn(U1, out)
        for u in (U2, U3, U4):
            self.assertNotIn(u, out)

    def test_persona_b_keeps_only_the_nurse(self):
        out = self.run_sweep(B)
        self.assertIn(U2, out)
        for u in (U1, U3, U4):
            self.assertNotIn(u, out)

    def test_sources_yaml_title_filters_are_ignored(self):
        cfg = {"titles_include": ["nurse"], "sources": [{"employer": "Acme", "kind": "fake"}]}
        out = self.run_sweep(A, cfg)
        self.assertIn(U1, out)
        self.assertNotIn(U2, out)
        self.assertIn("ignored", out)

    def test_no_note_without_title_filters(self):
        self.assertNotIn("ignored", self.run_sweep(A))

    def test_relevance_function(self):
        self.assertIsNone(self.sweep.relevance("Data Analyst Intern", A))
        self.assertEqual(self.sweep.relevance("Data Analyst, Demand Forecasting", A), 1)
        self.assertEqual(self.sweep.relevance("Data Analyst", A), 0)

    def test_min_relevance_defaults_to_zero(self):
        self.assertIn(U4, self.run_sweep(A, hits=[("Data Analyst", U4, "Austin, TX")]))
        cfg = {"min_relevance": 1, "sources": [{"employer": "Acme", "kind": "fake"}]}
        self.assertNotIn(U4, self.run_sweep(A, cfg, hits=[("Data Analyst", U4, "Austin, TX")]))

    def test_workday_without_queries_uses_pack_queries(self):
        seen = []
        fake = lambda src: seen.append(src.get("queries")) or iter([])
        cfg = {"sources": [{"employer": "W", "kind": "workday", "host": "h", "tenant": "t", "site": "s"}]}
        self.sweep.sweep(cfg, A, dry_run=True, fetchers={"workday": fake})
        self.assertEqual(seen, [["data analyst"]])

    def test_source_queries_win(self):
        seen = []
        fake = lambda src: seen.append(src.get("queries")) or iter([])
        cfg = {"sources": [{"employer": "W", "kind": "workday", "queries": ["x"]}]}
        self.sweep.sweep(cfg, A, dry_run=True, fetchers={"workday": fake})
        self.assertEqual(seen, [["x"]])

    def test_fetch_workday_lists_all_without_any_queries(self):
        seen = []
        with mock.patch.object(sweep, "http_json", lambda url, body=None: seen.append(body) or {"jobPostings": []}):
            list(sweep.fetch_workday({"host": "h", "tenant": "t", "site": "s"}))
        self.assertEqual([b["searchText"] for b in seen], [""])

    def test_main_help_fetches_nothing(self):
        fetched = []
        with mock.patch.dict(sweep.FETCHERS, {k: (lambda src: fetched.append(1) or iter([])) for k in sweep.FETCHERS}):
            with self.assertRaises(SystemExit) as cm, mock.patch("sys.stdout") as out:
                sweep.main(["--help"])
        self.assertEqual(cm.exception.code, 0)
        self.assertEqual(fetched, [])
        self.assertIn("--dry-run", "".join(c.args[0] for c in out.write.call_args_list))

    def test_main_missing_pack_exits_with_message(self):
        with tempfile.TemporaryDirectory() as home, mock.patch.dict(os.environ, {"KIT_HOME": home}):
            (Path(home) / "sources.yaml").write_text("sources: []\n")
            with self.assertRaises(SystemExit) as cm:
                sweep.main([])
        self.assertIn("pack.yaml", str(cm.exception))

    def test_main_invalid_pack_exits_with_message(self):
        with tempfile.TemporaryDirectory() as home, mock.patch.dict(os.environ, {"KIT_HOME": home}):
            (Path(home) / "sources.yaml").write_text("sources: []\n")
            (Path(home) / "pack.yaml").write_text("name: x\n")
            with self.assertRaises(SystemExit) as cm:
                sweep.main([])
        self.assertIn("pack.yaml", str(cm.exception))

    def test_fetchers_match_feed_kinds(self):
        self.assertEqual(set(sweep.FETCHERS), set(pack.FEED_KINDS))


if __name__ == "__main__":
    unittest.main()
