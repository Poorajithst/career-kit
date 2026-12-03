#!/usr/bin/env python3
"""Tests for the career tracker. Run: python3 -m unittest tracker/test_ct.py (from career/)."""
import importlib
import os
import pathlib
import sqlite3
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import _root  # noqa: E402,F401  (engine/ on sys.path)


class TrackerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["CT_DB"] = str(pathlib.Path(self.tmp.name) / "t.db")
        import ct
        self.ct = importlib.reload(ct)
        self.ct.init()

    def tearDown(self):
        os.environ.pop("CT_DB", None)
        self.tmp.cleanup()

    def test_add_and_list(self):
        self.ct.add("employers", ["name=Acme", "verdict=SPONSORS", "track=1"])
        self.assertIn("Acme", self.ct.ls("employers", ["verdict=SPONSORS"]))

    def test_rejects_bad_enum(self):
        with self.assertRaises(SystemExit):
            self.ct.add("employers", ["name=Bad", "verdict=MAYBE"])

    def test_rejects_unknown_column_and_table(self):
        with self.assertRaises(SystemExit):
            self.ct.add("employers", ["nme=Typo"])
        with self.assertRaises(SystemExit):
            self.ct.ls("nope", [])

    def test_set_updates_and_missing_row(self):
        self.ct.add("tasks", ["title=Do it", "due=2000-01-01"])
        self.ct.set_("tasks", "1", ["status=done"])
        self.assertIn("done", self.ct.ls("tasks", []))
        with self.assertRaises(SystemExit):
            self.ct.set_("tasks", "99", ["status=done"])

    def test_due_shows_overdue_open_tasks_only(self):
        self.ct.add("tasks", ["title=Overdue", "due=2000-01-01"])
        self.ct.add("tasks", ["title=Finished", "due=2000-01-01", "status=done"])
        out = self.ct.due(7)
        self.assertIn("Overdue", out)
        self.assertNotIn("Finished", out)

    def test_sent_logs_hash_and_blocks_duplicates(self):
        self.ct.add("employers", ["name=Acme"])
        self.ct.add("postings", ["employer_id=1", "title=TPM"])
        resume = pathlib.Path(self.tmp.name) / "r.pdf"
        resume.write_bytes(b"resume")
        sent_dir = self.ct.REPO.sent_dir
        existed = sent_dir.exists()
        before = set(sent_dir.iterdir()) if existed else set()
        try:
            self.assertIn("logged", self.ct.sent("1", str(resume)))
            row = sqlite3.connect(os.environ["CT_DB"]).execute(
                "SELECT resume_sha256, (SELECT status FROM postings WHERE id=1) FROM applications").fetchone()
            self.assertEqual(len(row[0]), 64)
            self.assertEqual(row[1], "applied")
            with self.assertRaises(SystemExit):
                self.ct.sent("1", str(resume))
        finally:
            for f in set(sent_dir.iterdir()) - before:   # remove only the copy this test made
                f.unlink()
            if not existed:
                sent_dir.rmdir()

    def test_wage_lookup(self):
        import sqlite3 as sq
        con = sq.connect(os.environ["CT_DB"])
        con.execute("INSERT INTO wages VALUES ('42660','Seattle-Tacoma-Bellevue, WA','15-2051',1,2,133349,158350)")
        con.commit()
        out = self.ct.wage("15-2051", "Seattle")
        self.assertIn("133349", out)
        self.assertIn("(no rows)", self.ct.wage("15-2051", "Nowhere"))

    def test_wage_names_the_packs_wage_source_first(self):
        """Cap-subject employers file at ALC levels: the wage table says which DOL file it came from."""
        import shutil
        from unittest import mock
        import paths
        self.assertEqual(self.ct.wage("15-2051", "Nowhere").splitlines()[0], "source: ALC (ALC_Export.csv)")
        home = pathlib.Path(self.tmp.name) / "me"
        shutil.copytree(paths.home(), home)
        pack_file = home / "pack.yaml"
        pack_file.write_text(pack_file.read_text(encoding="utf-8") + "wage_source: acwia\n", encoding="utf-8")
        with mock.patch.dict(os.environ, {"KIT_HOME": str(home)}):
            self.assertEqual(self.ct.wage("15-2051", "Nowhere").splitlines()[0], "source: ACWIA (EDC_Export.csv)")
            pack_file.unlink()
            out = self.ct.wage("15-2051", "Nowhere")
        self.assertNotIn("source:", out)
        self.assertIn("(no rows)", out)

    def test_sweep_filters_dedupes_and_dry_run(self):
        import sweep
        sweep = importlib.reload(sweep)
        import pack
        import paths
        pk = pack.load(paths.pack())
        cfg = {"min_relevance": 1, "sources": [{"employer": "Acme", "kind": "fake"}]}
        hits = [("Data Analyst, Demand Forecasting", "u1", "Boston, MA"),
                ("Data Analyst, Demand Forecasting", "u2", "Dublin, Ireland"),
                ("Data Analyst Intern, Demand Forecasting", "u3", "Austin, TX"),
                ("Data Analyst", "u4", "Remote")]
        fake = {"fake": lambda src: iter(hits)}
        self.assertIn("would add 1", sweep.sweep(cfg, pk, dry_run=True, fetchers=fake))
        self.assertIn("(no rows)", self.ct.ls("postings", []))
        self.assertIn("added 1", sweep.sweep(cfg, pk, fetchers=fake))
        self.assertIn("added 0", sweep.sweep(cfg, pk, fetchers=fake))   # same URL is not added twice

    def test_sql_is_read_only(self):
        with self.assertRaises(SystemExit):
            self.ct.sql("DELETE FROM tasks")
        self.assertIn("(no rows)", self.ct.sql("SELECT * FROM tasks"))


if __name__ == "__main__":
    unittest.main()
