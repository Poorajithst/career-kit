#!/usr/bin/env python3
"""Tests for the events log: every existing write path appends its event, events_by_day, ct.py log and note.

Run from career/:  python3 -m unittest tracker/test_events.py -v
"""
import datetime as dt
import importlib
import os
import pathlib
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import _root  # noqa: E402,F401  (engine/ on sys.path)

import repo  # noqa: E402
from test_pages import PageTest  # noqa: E402
from test_web import TempDB  # noqa: E402
from web import actions  # noqa: E402

BASE = "http://127.0.0.1:5057"

SWEEP_CFG = {"titles_include": ["program manager"], "titles_exclude": [], "relevance_terms": ["security"],
             "min_relevance": 1, "sources": [{"employer": "Acme", "kind": "fake"}]}
SWEEP_HITS = [("Security Program Manager", "https://x.test/1", "Boston, MA"),
              ("Security Program Manager II", "https://x.test/2", "Remote")]


class EventsTest(TempDB):
    def events(self, **filters):
        return self.repo.list("events", filters or None)

    def make_application(self):
        _, post = self.seed_basic()
        pdf = self.dir / "r.pdf"
        pdf.write_bytes(b"%PDF-1.4 test")
        sent = self.repo.log_send(post["id"], pdf)
        return post, sent

    def test_log_event_validates_and_trims(self):
        ev = self.repo.log_event("note", "x" * 600)
        self.assertEqual(len(ev["summary"]), 500)
        self.assertEqual(ev["actor"], "claude")
        with self.assertRaises(repo.ValidationError):
            self.repo.log_event("bogus", "x")
        with self.assertRaises(repo.ValidationError):
            self.repo.log_event("note", "x", actor="someone")
        with self.assertRaises(repo.ValidationError):
            self.repo.log_event("note", "   ")
        with self.assertRaises(repo.ValidationError):
            self.repo.log_event("note", "x", posting_id=999)

    def test_score_writes_score_event(self):
        _, post = self.seed_basic()
        self.repo.score_posting(post["id"], 4, "apply", "fits")
        evs = self.events()
        self.assertEqual(len(evs), 1)
        self.assertEqual((evs[0]["kind"], evs[0]["actor"], evs[0]["posting_id"]), ("score", "claude", post["id"]))
        self.assertIn("fit 4", evs[0]["summary"])

    def test_score_actor_keyword(self):
        _, post = self.seed_basic()
        self.repo.score_posting(post["id"], 3, "stretch", "", actor="user")
        self.assertEqual(self.events()[0]["actor"], "user")

    def test_skip_decision_writes_skip_event(self):
        _, post = self.seed_basic()
        self.repo.score_posting(post["id"], 1, "skip", "wrong domain")
        evs = self.events()
        self.assertEqual([e["kind"] for e in evs], ["skip"])
        self.assertIn("wrong domain", evs[0]["summary"])

    def test_failed_score_writes_no_event(self):
        _, post = self.seed_basic()
        with self.assertRaises(repo.ValidationError):
            self.repo.score_posting(post["id"], 9, "apply", "")
        self.assertEqual(self.events(), [])

    def test_bulk_skip_one_event_per_posting(self):
        emp, post = self.seed_basic()
        other = self.repo.create("postings", {"employer_id": emp["id"], "title": "Infra TPM", "url": "u2"})
        self.repo.skip_postings([post["id"], other["id"]], "location", actor="user")
        evs = self.events()
        self.assertEqual(sorted(e["posting_id"] for e in evs), sorted([post["id"], other["id"]]))
        self.assertEqual({(e["kind"], e["actor"]) for e in evs}, {("skip", "user")})

    def test_log_send_writes_submitted_event_with_application_id(self):
        post, sent = self.make_application()
        evs = self.events()
        self.assertEqual(len(evs), 1)
        self.assertEqual((evs[0]["kind"], evs[0]["posting_id"], evs[0]["application_id"]),
                         ("submitted", post["id"], sent["application_id"]))

    def test_stage_event_only_on_change(self):
        _, sent = self.make_application()
        app_id = sent["application_id"]
        base = len(self.events())
        self.repo.update("applications", app_id, {"stage": "loop"}, actor="user")
        stage = self.events(kind="stage")
        self.assertEqual(len(stage), 1)
        self.assertEqual((stage[0]["actor"], stage[0]["application_id"]), ("user", app_id))
        self.assertIn("loop", stage[0]["summary"])
        self.repo.update("applications", app_id, {"stage": "loop"})
        self.repo.update("applications", app_id, {"notes": "called"})
        self.assertEqual(len(self.events()), base + 1)

    def test_stage_update_missing_row_writes_nothing(self):
        with self.assertRaises(repo.NotFoundError):
            self.repo.update("applications", 42, {"stage": "loop"})
        self.assertEqual(self.events(), [])

    def test_sweep_real_run_logs_event(self):
        fake = {"fake": lambda src: iter(SWEEP_HITS)}
        actions.sweep_run(True, fetchers=fake, cfg=SWEEP_CFG, repo_=self.repo)
        self.assertEqual(self.events(), [])
        res = actions.sweep_run(False, fetchers=fake, cfg=SWEEP_CFG, repo_=self.repo)
        self.assertEqual(res["added"], 2)
        evs = self.events()
        self.assertEqual([(e["kind"], e["actor"], e["summary"]) for e in evs],
                         [("sweep", "claude", "sweep added 2 postings")])

    def test_delete_posting_with_events_refused(self):
        _, post = self.seed_basic()
        self.repo.score_posting(post["id"], 2, "skip", "no")
        with self.assertRaisesRegex(repo.ConflictError, "events"):
            self.repo.delete("postings", post["id"])

    def test_events_by_day_groups_local_dates(self):
        _, post = self.seed_basic()
        stamps = ["2026-11-29T03:30:00Z", "2026-11-29T15:00:00Z"]
        with self.repo.connect() as con:
            ids = [con.execute("INSERT INTO events (ts, kind, actor, summary, posting_id) VALUES (?, 'note', "
                               "'claude', ?, ?)", (ts, f"e{i}", post["id"])).lastrowid for i, ts in enumerate(stamps)]
        local = [dt.datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone() for ts in stamps]
        expected = {}
        for ev_id, when in sorted(zip(ids, local), key=lambda p: p[1], reverse=True):
            expected.setdefault(when.date().isoformat(), []).append(ev_id)
        today = max(local).date()
        got = self.repo.events_by_day(2, today=today)
        self.assertEqual([(d, [r["id"] for r in rows]) for d, rows in got], list(expected.items()))
        first = got[0][1][0]
        self.assertEqual((first["employer"], first["title"]), ("Acme", "Data Analyst"))
        self.assertEqual(first["time"], max(local).strftime("%H:%M"))
        self.assertEqual(self.repo.events_by_day(1, today=today + dt.timedelta(days=5)), [])

    def test_events_by_day_bounds(self):
        for bad in (0, 91, "x"):
            with self.subTest(days=bad):
                with self.assertRaises(repo.ValidationError):
                    self.repo.events_by_day(bad)


class UiActorTest(PageTest):
    """HTML UI writes are logged with actor 'user'; the API keeps 'claude' (contract section 2)."""

    def actors(self, kind):
        return [e["actor"] for e in self.repo.list("events", {"kind": kind})]

    def test_page_writes_log_user(self):
        self.post(f"/postings/{self.p1['id']}/score", {"fit": "4", "decision": "apply", "reason": "fits"})
        self.post("/postings/skip", {"ids": [str(self.p2["id"])], "reason": "location"})
        self.post(f"/pipeline/{self.app_row['id']}/stage", {"stage": "loop"})
        self.post(f"/pipeline/{self.app_row['id']}", {"stage": "offer", "sponsor_confirmed": "0"})
        out = pathlib.Path(self.app.config["OUT_DIR"])
        out.mkdir(parents=True, exist_ok=True)
        (out / "r.pdf").write_bytes(b"%PDF-1.4 test")
        self.post("/resumes/log-send", {"file": "r.pdf", "posting_id": str(self.p1["id"])})
        self.app.config.update(SWEEP_FETCHERS={"fake": lambda src: iter(SWEEP_HITS)}, SWEEP_CONFIG=SWEEP_CFG)
        self.post("/sweep", {"mode": "add"})
        for kind, n in (("score", 1), ("skip", 1), ("stage", 2), ("submitted", 1), ("sweep", 1)):
            with self.subTest(kind=kind):
                self.assertEqual(self.actors(kind), ["user"] * n)

    def test_api_score_logs_claude(self):
        token = self.app.config["API_TOKEN"]
        r = self.client.post(f"/api/v1/postings/{self.p1['id']}/score", json={"fit": 4, "decision": "apply"},
                             headers={"Authorization": f"Bearer {token}"}, base_url=BASE)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(self.actors("score"), ["claude"])


class EventsCliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["CT_DB"] = str(pathlib.Path(self.tmp.name) / "t.db")
        import ct
        self.ct = importlib.reload(ct)
        self.ct.init()

    def tearDown(self):
        os.environ.pop("CT_DB", None)
        self.tmp.cleanup()

    def test_cli_log_and_note(self):
        self.ct.add("employers", ["name=Acme"])
        self.ct.add("postings", ["employer_id=1", "title=TPM"])
        out = self.ct.note(["hello", "--posting", "1"])
        self.assertRegex(out, r"^events #\d+ noted$")
        log = self.ct.log(["--days", "1"])
        self.assertIn("hello", log)
        self.assertRegex(log.splitlines()[0], r"^\d{4}-\d{2}-\d{2}$")
        self.assertRegex(log.splitlines()[1], r"^\d{2}:\d{2}  note  claude  hello$")
        self.assertIn("hello", self.ct.main(["log"]))

    def test_cli_note_errors(self):
        with self.assertRaises(SystemExit):
            self.ct.note([])
        with self.assertRaises(SystemExit):
            self.ct.note(["x", "--posting", "99"])
        with self.assertRaises(SystemExit):
            self.ct.log(["--days", "0"])
        self.assertEqual(self.ct.log([]), "(no events)")


if __name__ == "__main__":
    unittest.main()
