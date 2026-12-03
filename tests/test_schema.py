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
