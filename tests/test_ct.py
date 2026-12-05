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

    def test_digest_and_approval_commands(self):
        from unittest import mock
        import repo_packets  # noqa: F401
        from _persona import init_repo
        import repo
        d = pathlib.Path(self.tmp.name)
        out = d / "out"
        out.mkdir()
        (out / "r.pdf").write_bytes(b"%PDF-1.4 test")
        (d / "jd.txt").write_text("JD", encoding="utf-8")
        (d / "settings.yaml").write_text("automation:\n  auto_submit: true\n  daily_cap: 5\n  password_manager: browser\n",
                                         encoding="utf-8")
        r = repo.Repo(d / "p.db", sent_dir=d / "sent", packets_dir=d / "packets", jd_dir=d / "jd", out_dir=out)
        init_repo(r)
        emp = r.create("employers", {"name": "Example Co"})
        posts = [r.create("postings", {"employer_id": emp["id"], "title": t, "url": u}) for t, u in (
            ("Analyst, Data", "https://job-boards.greenhouse.io/example-research/jobs/1234500001"),
            ("Analyst, Ops", "https://jobs.lever.co/example/abc"), ("Analyst, Risk", "https://x.test/1"))]
        pks = [r.save_packet(p["id"], out / "r.pdf", apply_url=p["url"], jd=d / "jd.txt",
                             **({"ats": "other"} if "x.test" in p["url"] else {})) for p in posts]
        from automation import Automation
        r.approve_packet(pks[0]["id"], automation=Automation(True, 5, "browser"))
        r.claim_auto_submit(pks[0]["id"], automation=Automation(True, 5, "browser"))
        with mock.patch.object(self.ct, "REPO", r), mock.patch.object(self.ct.paths, "settings", return_value=d / "settings.yaml"):
            text = self.ct.main(["digest"])
            for word in ("1 of 5 used today", "Approved", "Waiting for approval", "Fill only", "Analyst, Data",
                         "Analyst, Ops", "Analyst, Risk", "http://127.0.0.1:5057/approvals"):
                self.assertIn(word, text)
            self.assertEqual(text.count("PURA pressed Submit on "), 1)      # R17: the claimed packet only
            self.assertIn("no confirmation logged. Check the employer's site before approving again.", text)
            import io
            from contextlib import redirect_stderr
            with redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit) as cm:
                self.ct.main(["packet", str(posts[1]["id"]), "approve"])
            self.assertEqual(cm.exception.code, 2)
            self.assertIn("Claude does not approve", err.getvalue())
            self.assertEqual(r.packet_view(pks[1]["id"])["status"], "ready")
            self.assertIn("revoked", self.ct.main(["packet", str(posts[0]["id"]), "revoke"]))
            self.assertEqual(r.packet_view(pks[0]["id"])["status"], "ready")
            with self.assertRaises(SystemExit):
                self.ct.main(["packet", str(posts[0]["id"]), "revoke"])

    def test_approve_refusal_message_is_exact(self):
        import io
        from contextlib import redirect_stderr
        buf = io.StringIO()
        with redirect_stderr(buf), self.assertRaises(SystemExit) as cm:
            self.ct.main(["packet", "7", "approve"])
        self.assertEqual(cm.exception.code, 2)
        self.assertEqual(buf.getvalue().strip(), "Claude does not approve; only you do, on the Approvals page "
                         "(http://127.0.0.1:5057/approvals)")


if __name__ == "__main__":
    unittest.main()
