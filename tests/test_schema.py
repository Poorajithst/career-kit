import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _root import ENGINE  # noqa: E402
from _persona import persona_home  # noqa: E402

import repo  # noqa: E402

# The packets table as Plans 1-4 created it (git show 3fa524e:engine/schema.sql).
PLAN4_PACKETS = """CREATE TABLE IF NOT EXISTS packets (
  id INTEGER PRIMARY KEY,
  posting_id INTEGER NOT NULL UNIQUE REFERENCES postings(id),
  apply_url TEXT NOT NULL,
  match_key TEXT NOT NULL,
  ats TEXT NOT NULL CHECK (ats IN ('greenhouse', 'lever', 'ashby', 'workday', 'icims', 'eightfold', 'google', 'amazon',
                                  'taleo', 'peopleadmin', 'interfolio', 'other')),
  resume_file TEXT NOT NULL,                             -- source, relative to the user's folder (provenance only)
  resume_sha256 TEXT NOT NULL,                           -- of the frozen copy packets/<id>/<name>
  answers_json TEXT NOT NULL DEFAULT '{"standard": {}, "custom": []}',
  account_email TEXT,
  status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'ready', 'prefilled', 'submitted', 'abandoned')),
  prepared_at TEXT NOT NULL,                             -- UTC ISO-8601 ...Z
  prefilled_at TEXT,
  submitted_at TEXT,
  jd_snapshot TEXT,
  applicant_count INTEGER,
  source TEXT CHECK (source IN ('linkedin', 'feed', 'referral', 'other')),
  fill_report_json TEXT,
  notes TEXT
);
"""
PLAN4_COLUMNS = ("id", "posting_id", "apply_url", "match_key", "ats", "resume_file", "resume_sha256", "answers_json",
                 "account_email", "status", "prepared_at", "prefilled_at", "submitted_at", "jd_snapshot",
                 "applicant_count", "source", "fill_report_json", "notes")
PLAN4_ROW = (7, 1, "https://job-boards.greenhouse.io/example-research/jobs/1234500001", "greenhouse/1234500001",
             "greenhouse", "out/r.pdf", "a" * 64, '{"standard": {"firstName": "Jordan"}, "custom": []}',
             "jordan@example.com", "prefilled", "2026-11-29T21:04:05Z", "2026-11-30T10:00:00Z", None,
             "jd/1-2026-11-29.txt", 12, "feed",
             '{"runs": [{"at": "2026-11-30T10:00:00Z", "url": "https://job-boards.greenhouse.io/x", '
             '"filled": [], "unmatched": []}]}', "persona note")


class SchemaTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db = Path(self._tmp.name) / "t.db"
        repo.Repo(self.db).init()
        self.con = sqlite3.connect(self.db)
        self.con.execute("PRAGMA foreign_keys = ON")

    def tearDown(self):
        self.con.close()
        self._tmp.cleanup()

    def _event(self, actor):
        self.con.execute("INSERT INTO events (kind, actor, summary) VALUES ('note', ?, 'x')", (actor,))

    def test_actor_values(self):
        self.assertEqual(repo.EVENT_ACTORS, ("claude", "user", "extension"))
        with self.assertRaises(sqlite3.IntegrityError):
            self._event("someone")
        self._event("user")

    def test_cap_exempt(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.con.execute("INSERT INTO employers (name, cap_exempt) VALUES ('A', 'maybe')")
        self.con.execute("INSERT INTO employers (name, cap_exempt, cap_exempt_source) "
                         "VALUES ('B', 'likely', 'university hospital affiliate')")
        row = self.con.execute("SELECT cap_exempt FROM employers WHERE name = 'C'").fetchone()
        self.assertIsNone(row)
        self.con.execute("INSERT INTO employers (name) VALUES ('C')")
        self.assertEqual(self.con.execute("SELECT cap_exempt FROM employers WHERE name = 'C'").fetchone()[0], "unknown")

    def test_track_references_tracks_table(self):
        self.con.execute("INSERT INTO tracks (id, name) VALUES (7, 'Clinical research')")
        self.con.execute("INSERT INTO employers (name, track) VALUES ('D', 7)")
        with self.assertRaises(sqlite3.IntegrityError):
            self.con.execute("INSERT INTO employers (name, track) VALUES ('E', 99)")

    def test_ats_includes_new_sites(self):
        cols = self.con.execute("SELECT sql FROM sqlite_master WHERE name = 'packets'").fetchone()[0]
        for ats in ("interfolio", "taleo", "peopleadmin"):
            self.assertIn(f"'{ats}'", cols)

    def test_track_comment_points_at_tracks_table(self):
        line = next(l for l in (ENGINE / "schema.sql").read_text(encoding="utf-8").splitlines()
                    if l.strip().startswith("track INTEGER"))
        self.assertIn("REFERENCES tracks(id)", line)
        self.assertIn("see the tracks table", line)

    def test_plan4_database_migrates(self):
        """Review Focus 1: a Plan 1-4 packets table is rebuilt with the new CHECK and columns, rows kept."""
        self.con.execute("DROP TABLE packets")
        self.con.executescript(PLAN4_PACKETS + "CREATE INDEX IF NOT EXISTS packets_match_key ON packets(match_key);")
        self.con.execute("INSERT INTO employers (id, name) VALUES (1, 'Example Research Institute')")
        self.con.execute("INSERT INTO postings (id, employer_id, title) VALUES (1, 1, 'Research Analyst')")
        self.con.execute(f"INSERT INTO packets ({', '.join(PLAN4_COLUMNS)}) VALUES ({', '.join('?' * 18)})", PLAN4_ROW)
        self.con.commit()
        r = repo.Repo(self.db)
        r.init()
        cols = [c[1] for c in self.con.execute("PRAGMA table_info(packets)")]
        row = dict(zip(cols, self.con.execute("SELECT * FROM packets").fetchone()))
        self.assertEqual({k: row[k] for k in PLAN4_COLUMNS}, dict(zip(PLAN4_COLUMNS, PLAN4_ROW)))
        for new in ("approved_at", "auto_claimed_at", "submit_mode"):
            self.assertIsNone(row[new])
        self.assertIn("approved", r.meta("packets")["enums"]["status"])
        self.assertEqual(r.meta("packets")["enums"]["submit_mode"], ["manual", "auto"])
        indexes = self.con.execute("SELECT name FROM sqlite_master WHERE type = 'index' AND tbl_name = 'packets'")
        self.assertIn("packets_match_key", [i[0] for i in indexes])
        claims = [c[1] for c in self.con.execute("PRAGMA table_info(auto_claims)")]
        self.assertEqual(claims, ["id", "packet_id", "claimed_at"])          # added by init's executescript
        ddl = self.con.execute("SELECT sql FROM sqlite_master WHERE name = 'packets'").fetchone()[0]
        r.init()
        self.assertEqual(self.con.execute("SELECT sql FROM sqlite_master WHERE name = 'packets'").fetchone()[0], ddl)
        self.assertFalse(repo._migrate_packets(self.con))
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM packets").fetchone()[0], 1)


    def plan4_database(self):
        """Turn the temp database into one made by Plans 1-4 that holds one packet."""
        self.con.execute("DROP TABLE packets")
        self.con.execute("DROP TABLE auto_claims")
        self.con.executescript(PLAN4_PACKETS + "CREATE INDEX IF NOT EXISTS packets_match_key ON packets(match_key);")
        self.con.execute("INSERT INTO employers (id, name) VALUES (1, 'Example Research Institute')")
        self.con.execute("INSERT INTO postings (id, employer_id, title) VALUES (1, 1, 'Research Analyst')")
        self.con.execute(f"INSERT INTO packets ({', '.join(PLAN4_COLUMNS)}) VALUES ({', '.join('?' * 18)})", PLAN4_ROW)
        self.con.commit()

    def test_web_start_migrates_a_plan4_database(self):
        """R16: python3 engine/web.py runs init before it serves, so /approvals and /match work on an old database."""
        import contextlib
        import importlib.util
        import io
        from unittest import mock
        self.plan4_database()
        spec = importlib.util.spec_from_file_location("web_launcher", ENGINE / "web.py")
        launcher = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(launcher)
        app = mock.Mock(config={"TOKEN_FILE": "token"})
        with mock.patch.dict(os.environ, {"CT_DB": str(self.db)}), \
                mock.patch.object(launcher, "create_app", return_value=app) as create, \
                contextlib.redirect_stdout(io.StringIO()):
            launcher.main(["--port", "5060"])
        create.assert_called_once()
        app.run.assert_called_once()
        ddl = self.con.execute("SELECT sql FROM sqlite_master WHERE name = 'packets'").fetchone()[0]
        self.assertIn("'approved'", ddl)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM auto_claims").fetchone()[0], 0)
        self.assertEqual(self.con.execute("SELECT id, status FROM packets").fetchall(), [(7, "prefilled")])

    def test_migration_rechecks_under_the_write_lock(self):
        """M2-1: an init that loses the race (another init migrated after its first look) changes nothing."""
        self.plan4_database()
        db = self.db

        class Racing(sqlite3.Connection):
            raced = False

            def execute(self, sql, *args):
                if sql == "BEGIN IMMEDIATE" and not Racing.raced:
                    Racing.raced = True
                    repo.Repo(db).init()                       # the other init wins and commits
                    other = sqlite3.connect(db)
                    other.execute("UPDATE packets SET approved_at = '2026-12-03T10:00:00Z', status = 'approved'")
                    other.commit()
                    other.close()
                return super().execute(sql, *args)

        con = sqlite3.connect(db, factory=Racing)
        try:
            self.assertFalse(repo._migrate_packets(con))
            con.commit()
        finally:
            con.close()
        self.assertTrue(Racing.raced)
        self.assertEqual(self.con.execute("SELECT status, approved_at FROM packets").fetchone(),
                         ("approved", "2026-12-03T10:00:00Z"))

class CtInitTracksTest(unittest.TestCase):
    def test_init_creates_persona_tracks(self):
        home = persona_home()
        try:
            env = {**os.environ, "KIT_HOME": str(home)}
            env.pop("CT_DB", None)
            done = subprocess.run([sys.executable, str(ENGINE / "ct.py"), "init"], env=env,
                                  capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr)
            con = sqlite3.connect(home / "tracker.db")
            self.assertEqual(con.execute("SELECT id, name FROM tracks").fetchall(), [(1, "Data analytics")])
            con.close()
        finally:
            shutil.rmtree(home.parent, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
