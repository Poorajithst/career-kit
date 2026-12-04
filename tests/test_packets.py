#!/usr/bin/env python3
"""Tests for the packets and events tables: schema, migration and write protection. Temp databases only.

Run from career/:  python3 -m unittest tracker/test_packets.py -v
"""
import contextlib
import hashlib
import io
import json
import pathlib
import re
import sqlite3
import stat
import sys
import tempfile
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import _root  # noqa: E402,F401  (engine/ on sys.path)
import paths  # noqa: E402
from _persona import init_repo  # noqa: E402

import repo  # noqa: E402
import repo_packets  # noqa: E402
from test_web import TempDB  # noqa: E402

TS = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


class SchemaTest(TempDB):
    def test_new_tables_and_enums(self):
        self.assertEqual(self.repo.meta("packets")["enums"]["status"],
                         ["draft", "ready", "prefilled", "approved", "submitted", "abandoned"])
        self.assertEqual(self.repo.meta("events")["enums"]["actor"], ["claude", "user", "extension"])
        self.assertIn("packets", repo.TABLES)
        self.assertIn("events", repo.TABLES)

    def test_event_constants_match_schema(self):
        self.assertEqual(list(repo.EVENT_KINDS), self.repo.meta("events")["enums"]["kind"])
        self.assertEqual(list(repo.EVENT_ACTORS), self.repo.meta("events")["enums"]["actor"])

    def test_repo_dirs_default_and_override(self):
        r = repo.Repo(self.dir / "x.db")
        self.assertEqual(r.packets_dir, paths.packets())
        self.assertEqual(r.jd_dir, paths.jd())
        self.assertEqual(r.out_dir, paths.out())
        r2 = repo.Repo(self.dir / "x.db", packets_dir=self.dir / "p", jd_dir=self.dir / "j", out_dir=self.dir / "o")
        self.assertEqual((r2.packets_dir, r2.jd_dir, r2.out_dir), (self.dir / "p", self.dir / "j", self.dir / "o"))

    def test_init_twice_is_noop(self):
        emp = self.repo.create("employers", {"name": "Acme"})
        init_repo(self.repo)
        self.assertEqual(self.repo.get("employers", emp["id"])["name"], "Acme")

    def test_generic_writes_to_packets_refused(self):
        _, post = self.seed_basic()
        row = {"posting_id": post["id"], "apply_url": "https://x.test/1", "match_key": "x.test/1", "ats": "other",
               "resume_file": "out/r.pdf", "resume_sha256": "a" * 64, "prepared_at": "2026-11-29T21:04:05Z"}
        with self.assertRaisesRegex(repo.ValidationError, "packets are written by"):
            self.repo.create("packets", row)
        with self.assertRaisesRegex(repo.ValidationError, "packets are written by"):
            self.repo.update("packets", 1, {"status": "submitted"})
        with self.assertRaisesRegex(repo.ValidationError, "packets are written by"):
            self.repo.delete("packets", 1)
        self.assertEqual(self.repo.count("packets"), 0)

    def test_events_append_only(self):
        ev = self.repo.create("events", {"kind": "note", "actor": "claude", "summary": "x"})
        self.assertRegex(ev["ts"], TS)
        with self.assertRaisesRegex(repo.ValidationError, "append-only"):
            self.repo.update("events", ev["id"], {"summary": "y"})
        with self.assertRaisesRegex(repo.ValidationError, "append-only"):
            self.repo.delete("events", ev["id"])
        self.assertEqual(self.repo.get("events", ev["id"])["summary"], "x")

    def test_generic_event_create_is_note_only(self):
        """Ruling R2: generic writes (API POST /events, ct.py add events) may add notes only."""
        for kind in ("sweep", "score", "skip", "packet", "prefilled", "submitted", "stage"):
            with self.subTest(kind=kind):
                with self.assertRaises(repo.ValidationError) as cm:
                    self.repo.create("events", {"kind": kind, "actor": "claude", "summary": "forged"})
                self.assertEqual(cm.exception.code, "event_kind_not_allowed")
        self.assertEqual(self.repo.count("events"), 0)
        self.repo.log_event("submitted", "internal paths still write any kind")
        self.assertEqual(self.repo.count("events", {"kind": "submitted"}), 1)

    def test_generic_event_actor_and_ts_set_by_server(self):
        """Fix round 1, item 9: a generic note is always by claude, stamped now; body actor and ts are ignored."""
        ev = self.repo.create("events", {"kind": "note", "actor": "extension", "summary": "x",
                                         "ts": "2020-01-01T00:00:00Z"})
        self.assertEqual(ev["actor"], "claude")
        self.assertRegex(ev["ts"], TS)
        self.assertNotEqual(ev["ts"], "2020-01-01T00:00:00Z")
        ev = self.repo.create("events", {"kind": "note", "summary": "no actor given", "ts": "yesterday"})
        self.assertEqual(ev["actor"], "claude")

    def test_huge_or_bad_id_is_validation(self):
        """Fix round 1, item 5: ids above SQLite's INTEGER range are a 400, not an OverflowError."""
        for bad in (2 ** 63, "99999999999999999999999", 0, "x"):
            with self.subTest(id=bad):
                with self.assertRaises(repo.ValidationError):
                    self.repo.get("postings", bad)
        with self.assertRaises(repo.NotFoundError):
            self.repo.get("postings", 2 ** 63 - 1)

    def test_delete_posting_with_event_refused(self):
        _, post = self.seed_basic()
        self.repo.create("events", {"kind": "note", "actor": "claude", "summary": "x", "posting_id": post["id"]})
        with self.assertRaisesRegex(repo.ConflictError, "events"):
            self.repo.delete("postings", post["id"])

class CliEventsTest(unittest.TestCase):
    def test_cli_add_events_note_only(self):
        import ct
        with tempfile.TemporaryDirectory() as tmp:
            r = repo.Repo(pathlib.Path(tmp) / "t.db")
            r.init()
            with mock.patch.object(ct, "REPO", r):
                self.assertIn("added", ct.add("events", ["kind=note", "actor=claude", "summary=hello"]))
                with self.assertRaisesRegex(SystemExit, "note"):
                    ct.add("events", ["kind=submitted", "actor=claude", "summary=forged"])
            self.assertEqual(r.count("events"), 1)


class CliDirsTest(unittest.TestCase):
    def test_env_overrides_folders(self):
        import importlib
        import os
        with tempfile.TemporaryDirectory() as tmp:
            env = {"CT_DB": f"{tmp}/t.db", "CT_PACKETS_DIR": f"{tmp}/p", "CT_JD_DIR": f"{tmp}/j", "CT_OUT_DIR": f"{tmp}/o"}
            os.environ.update(env)
            try:
                import ct
                ct = importlib.reload(ct)
                self.assertEqual((str(ct.REPO.packets_dir), str(ct.REPO.jd_dir), str(ct.REPO.out_dir)),
                                 (env["CT_PACKETS_DIR"], env["CT_JD_DIR"], env["CT_OUT_DIR"]))
            finally:
                for k in env:
                    os.environ.pop(k, None)
                importlib.reload(ct)   # leave the module as other tests expect it (no DB is opened here)



GH_URL = "https://job-boards.greenhouse.io/example-research/jobs/1234500001"      # contract 6, row 1
GH_URL_2 = "https://boards.greenhouse.io/example-research/jobs/1234500001?gh_src=abc#app"   # row 2, same key
PDF = b"%PDF-1.4 test"
PDF_SHA = hashlib.sha256(PDF).hexdigest()
REPORT = {"url": GH_URL,
          "filled": [{"label": "First Name", "category": "firstName", "value": "Jordan", "source": "static-map"}],
          "unmatched": [{"label": "Why Example Co?", "category": None, "reason": "no-value"}]}


class PacketBase(unittest.TestCase):
    """Temp DB plus temp out/, packets/, jd/ and sent/ folders (never the real packets)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = pathlib.Path(self.tmp.name)
        self.out = self.dir / "out"
        self.out.mkdir()
        self.repo = repo.Repo(self.dir / "t.db", sent_dir=self.dir / "sent", packets_dir=self.dir / "packets",
                              jd_dir=self.dir / "jd", out_dir=self.out)
        init_repo(self.repo)
        self.emp = self.repo.create("employers", {"name": "Example Co"})
        self.post = self.repo.create("postings", {"employer_id": self.emp["id"], "title": "Analyst, Data",
                                                  "url": GH_URL, "status": "tailoring"})
        self.pdf = self.out / "r.pdf"
        self.pdf.write_bytes(PDF)
        self.jd = self.dir / "jd.txt"
        self.jd.write_text("Job description text", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def save(self, posting_id=None, **kw):
        kw.setdefault("apply_url", GH_URL)
        kw.setdefault("jd", self.jd)
        return self.repo.save_packet(posting_id or self.post["id"], kw.pop("resume", self.pdf), **kw)

    def events(self, kind):
        return self.repo.list("events", {"kind": kind})


class PacketRepoTest(PacketBase):
    def test_save_freezes_resume_and_sets_posting_ready(self):
        pk = self.save()
        frozen = self.dir / "packets" / str(pk["id"]) / "r.pdf"
        self.assertEqual(frozen.read_bytes(), PDF)
        self.assertEqual(stat.S_IMODE(frozen.parent.stat().st_mode), 0o700)
        self.assertEqual(pk["resume_sha256"], PDF_SHA)
        self.assertEqual(pk["resume"], {"filename": "r.pdf", "sha256": PDF_SHA, "size": len(PDF),
                                        "url": f"/api/v1/packets/{pk['id']}/resume"})
        self.assertEqual(pk["resume_file"], "out/r.pdf")
        self.assertEqual(self.repo.get("postings", self.post["id"])["status"], "ready")
        self.assertEqual((pk["match_key"], pk["ats"], pk["status"]), ("greenhouse/1234500001", "greenhouse", "ready"))
        self.assertEqual((pk["employer"], pk["title"]), ("Example Co", "Analyst, Data"))
        self.assertEqual(pk["answers"], {"standard": {}, "custom": []})
        self.assertIsNone(pk["last_run"])
        self.assertRegex(pk["prepared_at"], TS)
        self.assertTrue(pk["jd_snapshot"].endswith(f"-{repo.local_today()}.txt"))
        self.assertEqual((self.dir / "jd" / pathlib.Path(pk["jd_snapshot"]).name).read_text(), "Job description text")
        self.assertEqual(len(self.events("packet")), 1)
        self.assertEqual(self.repo.packet_for_posting(self.post["id"])["id"], pk["id"])
        self.assertIsNone(self.repo.packet_for_posting(999))

    def test_save_validates_answers_and_fields(self):
        pk = self.save(answers={"standard": {"salaryMin": "98000"}, "custom": [{"match": "In-Person?", "answer": "Yes"}]},
                       account_email="me@example.com", applicant_count=12, source="linkedin", notes="n")
        self.assertEqual(pk["answers"]["custom"], [{"match": "in-person?", "answer": "Yes"}])
        cases = {"eeo answer": {"answers": {"standard": {"gender": "x"}, "custom": []}},
                 "bad url": {"apply_url": "ftp://x/1"}, "bad ats": {"ats": "bamboohr"}, "bad source": {"source": "x"},
                 "bad email": {"account_email": "nope"}, "bad status": {"status": "submitted"},
                 "no jd": {"jd": None}, "jd not txt": {"jd": self.pdf}}
        for name, kw in cases.items():
            with self.subTest(name):
                with self.assertRaises(repo.ValidationError):
                    self.save(**kw)
        other = self.repo.create("postings", {"employer_id": self.emp["id"], "title": "Other"})
        draft = self.save(other["id"], jd=None, status="draft")        # a draft needs no JD
        self.assertEqual((draft["status"], draft["jd_snapshot"]), ("draft", None))
        self.assertEqual(self.repo.get("postings", other["id"])["status"], "found")   # only ready sets the posting
        kept = self.save(notes=None, answers=None)                     # an update keeps what is not given again
        self.assertEqual((kept["notes"], kept["account_email"], kept["applicant_count"]), ("n", "me@example.com", 12))
        self.assertEqual(kept["answers"]["standard"], {"salaryMin": "98000"})

    def test_rebuild_in_out_does_not_change_packet(self):
        pk = self.save()
        self.pdf.write_bytes(b"%PDF-1.4 rebuilt, other bytes")
        path, sha = self.repo.verify_frozen(self.repo.packet_view(pk["id"]))
        self.assertEqual((sha, path.read_bytes()), (PDF_SHA, PDF))

    def test_edited_frozen_copy_is_sha_mismatch(self):
        pk = self.save()
        frozen = self.repo.frozen_resume(pk)
        with frozen.open("ab") as f:
            f.write(b"x")
        with self.assertRaises(repo.ConflictError) as cm:
            self.repo.verify_frozen(pk)
        self.assertEqual(cm.exception.code, "resume_sha_mismatch")
        self.assertIn(f"expected {PDF_SHA[:12]}", str(cm.exception))
        frozen.unlink()
        with self.assertRaises(repo.NotFoundError) as cm:
            self.repo.verify_frozen(pk)
        self.assertEqual(cm.exception.code, "resume_missing")

    def test_resume_must_be_pdf_inside_out(self):
        (self.dir / "t.pdf").write_bytes(PDF)
        docx = self.out / "r.docx"
        docx.write_bytes(PDF)
        not_pdf = self.out / "fake.pdf"
        not_pdf.write_bytes(b"hello")
        big = self.out / "big.pdf"
        big.write_bytes(b"%PDF-" + b"0" * (5 * 1024 * 1024 - 4))
        for bad in (self.out / ".." / "t.db", self.out / ".." / "t.pdf", docx, not_pdf, big, self.out / "none.pdf"):
            with self.subTest(bad=bad.name):
                with self.assertRaises(repo.ValidationError):
                    self.save(resume=bad)
        self.assertEqual(self.repo.count("packets"), 0)

    def test_refused_when_application_exists(self):
        self.repo.log_send(self.post["id"], self.pdf)
        with self.assertRaises(repo.ConflictError):
            self.save()
        other = self.repo.create("postings", {"employer_id": self.emp["id"], "title": "Closed", "status": "closed"})
        with self.assertRaises(repo.ConflictError):
            self.save(other["id"])

    def test_update_resets_to_ready_and_keeps_history(self):
        """Contract 7 + 3.4: an update goes back to ready with a new frozen resume, and clears nothing else:
        prefilled_at stays the first-ever fill time (3.4 "set only if null") and the fill runs are kept."""
        pk = self.save()
        with mock.patch.object(repo_packets, "utc_now", return_value="2026-11-29T21:00:00Z"):
            self.repo.mark_prefilled(pk["id"], REPORT)
        self.out.joinpath("r2.pdf").write_bytes(b"%PDF-1.4 second")
        again = self.save(resume=self.out / "r2.pdf")
        self.assertEqual((again["id"], again["status"]), (pk["id"], "ready"))
        self.assertEqual(again["prefilled_at"], "2026-11-29T21:00:00Z")
        self.assertIsNone(again["submitted_at"])
        self.assertEqual(len(json.loads(again["fill_report_json"])["runs"]), 1)
        with mock.patch.object(repo_packets, "utc_now", return_value="2026-11-30T09:00:00Z"):
            refill = self.repo.mark_prefilled(pk["id"], REPORT)
        self.assertEqual((refill["prefilled_at"], refill["runs"]), ("2026-11-29T21:00:00Z", 2))
        self.assertEqual([p.name for p in self.repo.frozen_resume(again).parent.iterdir()], ["r2.pdf"])
        self.assertEqual(again["resume_sha256"], hashlib.sha256(b"%PDF-1.4 second").hexdigest())
        self.assertEqual(len(self.events("packet")), 2)

    def test_failed_update_keeps_old_frozen_copy(self):
        """Fix round 1, item 1: an update that fails (here at the JD write) leaves the old packet intact."""
        pk = self.save()
        self.out.joinpath("r2.pdf").write_bytes(b"%PDF-1.4 second")
        blocked = self.dir / "blocked"
        blocked.write_text("a file where the JD folder should be", encoding="utf-8")
        self.repo.jd_dir = blocked
        with self.assertRaises(repo.RepoError) as cm:
            self.save(resume=self.out / "r2.pdf")
        self.assertNotIn(str(self.dir), str(cm.exception))                       # no full paths in the message
        view = self.repo.packet_view(pk["id"])
        self.assertEqual((view["resume_sha256"], view["resume_file"]), (PDF_SHA, "out/r.pdf"))
        self.assertEqual(self.repo.verify_frozen(view)[1], PDF_SHA)
        self.assertEqual([p.name for p in self.repo.frozen_resume(view).parent.iterdir()], ["r.pdf"])
        self.assertEqual(len(self.events("packet")), 1)
        import ct
        with mock.patch.object(ct, "REPO", self.repo), self.assertRaises(SystemExit):
            ct.packet([str(self.post["id"]), str(self.out / "r2.pdf"), "--url", GH_URL, "--jd", str(self.jd)])

    def test_failed_freeze_keeps_old_frozen_copy(self):
        pk = self.save()
        self.out.joinpath("r2.pdf").write_bytes(b"%PDF-1.4 second")
        with mock.patch.object(repo_packets.os, "replace", side_effect=OSError(28, "No space left on device")):
            with self.assertRaisesRegex(repo.RepoError, "No space left"):
                self.save(resume=self.out / "r2.pdf")
        view = self.repo.packet_view(pk["id"])
        self.assertEqual(self.repo.verify_frozen(view)[1], PDF_SHA)
        self.assertEqual([p.name for p in self.repo.frozen_resume(view).parent.iterdir()], ["r.pdf"])

    def test_private_modes(self):
        """Fix round 1, item 8: packets/ and jd/ folders are 0700, the files in them 0600."""
        pk = self.save()
        frozen = self.repo.frozen_resume(pk)
        jd_file = self.dir / "jd" / pathlib.Path(pk["jd_snapshot"]).name
        for path, mode in ((self.dir / "packets", 0o700), (frozen.parent, 0o700), (self.dir / "jd", 0o700),
                           (frozen, 0o600), (jd_file, 0o600)):
            with self.subTest(path=path.name):
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), mode)

    def test_prefilled_appends_runs_keeps_first_time(self):
        pk = self.save()
        with mock.patch.object(repo_packets, "utc_now", return_value="2026-11-29T21:00:00Z"):
            first = self.repo.mark_prefilled(pk["id"], REPORT)
        with mock.patch.object(repo_packets, "utc_now", return_value="2026-11-29T22:00:00Z"):
            second = self.repo.mark_prefilled(pk["id"], REPORT)
        self.assertEqual(first, {"packet_id": pk["id"], "status": "prefilled", "prefilled_at": "2026-11-29T21:00:00Z",
                                 "runs": 1})
        self.assertEqual((second["runs"], second["prefilled_at"]), (2, "2026-11-29T21:00:00Z"))
        self.assertEqual(len(self.events("prefilled")), 2)
        self.assertEqual(self.events("prefilled")[0]["summary"], "prefilled 1 fields, 1 left for you (greenhouse)")
        self.assertEqual(self.events("prefilled")[0]["actor"], "extension")
        view = self.repo.packet_view(pk["id"])
        self.assertEqual(view["last_run"]["at"], "2026-11-29T22:00:00Z")
        self.assertEqual(self.repo.get("postings", self.post["id"])["status"], "ready")
        for i in range(19):
            report = {**REPORT, "url": f"{GH_URL}?run={i + 3}"}
            last = self.repo.mark_prefilled(pk["id"], report)
        self.assertEqual(last["runs"], 20)
        runs = json.loads(self.repo.packet_view(pk["id"])["fill_report_json"])["runs"]
        self.assertEqual(runs[0]["at"], "2026-11-29T22:00:00Z")      # the oldest (21:00) run was dropped
        self.assertEqual(runs[-1]["url"], f"{GH_URL}?run=21")
        with self.assertRaises(repo.ValidationError):
            self.repo.mark_prefilled(pk["id"], {"url": GH_URL, "filled": "x", "unmatched": []})
        with self.assertRaises(repo.NotFoundError):
            self.repo.mark_prefilled(999, REPORT)

    def test_submit_logs_send_once(self):
        pk = self.save()
        first = self.repo.submit_packet(pk["id"], url=GH_URL)
        sha12 = PDF_SHA[:12]
        self.assertEqual(first, {"packet_id": pk["id"], "posting_id": self.post["id"],
                                 "application_id": first["application_id"], "status": "submitted",
                                 "submitted_at": first["submitted_at"], "sha256": PDF_SHA,
                                 "sent_copy": f"sent/{sha12}_r.pdf", "already_submitted": False})
        self.assertRegex(first["submitted_at"], TS)
        app = self.repo.get("applications", first["application_id"])
        self.assertEqual((app["resume_sha256"], app["resume_file"]), (PDF_SHA, "r.pdf"))
        self.assertEqual(self.repo.get("postings", self.post["id"])["status"], "applied")
        self.assertEqual((self.dir / "sent" / f"{sha12}_r.pdf").read_bytes(), PDF)
        ev = self.events("submitted")
        self.assertEqual(len(ev), 1)
        self.assertEqual((ev[0]["actor"], ev[0]["posting_id"], ev[0]["application_id"]),
                         ("extension", self.post["id"], first["application_id"]))
        second = self.repo.submit_packet(pk["id"])
        self.assertEqual(second, {**first, "already_submitted": True})
        self.assertEqual((self.repo.count("applications"), len(self.events("submitted"))), (1, 1))

    def test_submit_refused_on_mismatch_logs_nothing(self):
        pk = self.save()
        with self.repo.frozen_resume(pk).open("ab") as f:
            f.write(b"x")
        with self.assertRaises(repo.ConflictError) as cm:
            self.repo.submit_packet(pk["id"])
        self.assertEqual(cm.exception.code, "resume_sha_mismatch")
        self.assertEqual(self.repo.count("applications"), 0)
        self.assertEqual(self.repo.packet_view(pk["id"])["status"], "ready")
        self.assertEqual(self.events("submitted"), [])
        self.assertFalse((self.dir / "sent").exists() and any((self.dir / "sent").iterdir()))

    def test_submit_conflict_when_application_made_by_hand(self):
        pk = self.save()
        self.repo.create("applications", {"posting_id": self.post["id"]})
        with self.assertRaises(repo.ConflictError) as cm:
            self.repo.submit_packet(pk["id"])
        self.assertEqual(cm.exception.code, "conflict")
        self.assertIn("fix by hand", str(cm.exception))

    def test_closed_states(self):
        pk = self.save()
        abandoned = self.repo.abandon_packet(self.post["id"], "role filled")
        self.assertEqual(abandoned["status"], "abandoned")
        self.assertEqual(self.events("packet")[-1]["summary"], "packet abandoned: role filled")
        for call in (lambda: self.repo.mark_prefilled(pk["id"], REPORT), lambda: self.repo.submit_packet(pk["id"])):
            with self.assertRaises(repo.ConflictError) as cm:
                call()
            self.assertEqual(cm.exception.code, "packet_closed")
            self.assertIn("abandoned", str(cm.exception))
        draft = self.save(jd=None, status="draft")         # an abandoned packet can be rebuilt
        with self.assertRaises(repo.ConflictError) as cm:
            self.repo.mark_prefilled(draft["id"], REPORT)
        self.assertEqual(cm.exception.code, "packet_closed")
        self.save()
        self.repo.submit_packet(pk["id"])
        with self.assertRaises(repo.ConflictError):
            self.save()
        with self.assertRaises(repo.ConflictError):
            self.repo.abandon_packet(self.post["id"])
        with self.assertRaises(repo.NotFoundError):
            self.repo.abandon_packet(999)

    def test_match_packets_returns_all_with_key(self):
        a = self.save()
        other = self.repo.create("postings", {"employer_id": self.emp["id"], "title": "Analyst, Data (Seattle)"})
        with mock.patch.object(repo_packets, "utc_now", return_value="2099-01-01T00:00:00Z"):
            b = self.save(other["id"], apply_url=GH_URL_2)
        rows = self.repo.match_packets("https://www.example.test/careers/jobs?gh_jid=1234500001")
        self.assertEqual([r["id"] for r in rows], [b["id"], a["id"]])          # newest first
        self.assertEqual(self.repo.match_packets("https://jobs.lever.co/x/y"), [])
        with self.assertRaises(repo.ValidationError):
            self.repo.match_packets("ftp://x/1")
        self.assertEqual([r["id"] for r in self.repo.packets_view()], [b["id"], a["id"]])
        self.assertEqual(self.repo.packets_view(status="prefilled"), [])
        with self.assertRaises(repo.ValidationError):
            self.repo.packets_view(status="nope")


class PacketCliTest(PacketBase):
    def test_cli_packet_create_show_submitted(self):
        import ct
        answers = self.dir / "a.json"
        answers.write_text(json.dumps({"standard": {"salaryMin": "98000"}, "custom": []}), encoding="utf-8")
        with mock.patch.object(ct, "REPO", self.repo):
            out = ct.packet([str(self.post["id"]), str(self.pdf), "--url", GH_URL, "--answers", str(answers),
                             "--jd", str(self.jd), "--applicants", "40", "--source", "linkedin"])
            self.assertEqual(out, f"packets #1 ready for posting #{self.post['id']} (greenhouse, key "
                                  f"greenhouse/1234500001), resume sha256 {PDF_SHA[:12]}, "
                                  f"JD jd/{self.post['id']}-{repo.local_today()}.txt")
            shown = ct.packet([str(self.post["id"]), "show"])
            self.assertIn(PDF_SHA[:12], shown)
            self.assertIn("salaryMin", shown)
            self.assertIn("applications #1 logged", ct.packet([str(self.post["id"]), "submitted"]))
            self.assertIn("already submitted", ct.packet([str(self.post["id"]), "submitted"]))
            self.assertEqual(self.events("submitted")[0]["actor"], "claude")
            for bad in ([str(self.post["id"]), "abandon"], ["999", "show"], [str(self.post["id"]), "show", "x"],
                        [str(self.post["id"]), str(self.pdf)],                       # --url missing
                        [str(self.post["id"]), str(self.pdf), "--url", GH_URL, "--answers", str(self.dir / "no.json")]):
                with self.subTest(argv=bad):
                    with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                        ct.packet(bad)

    def test_cli_abandon(self):
        import ct
        self.save()
        with mock.patch.object(ct, "REPO", self.repo):
            self.assertIn("abandoned", ct.packet([str(self.post["id"]), "abandon", "--reason", "role filled"]))
        self.assertEqual(self.repo.packet_for_posting(self.post["id"])["status"], "abandoned")


if __name__ == "__main__":
    unittest.main()
