#!/usr/bin/env python3
"""Tests for approved packets, auto-submit claims and the daily cap (Plan 5). Temp databases only.

Run from the kit root:  python3 -m unittest tests.test_packets_approval -v
"""
import dataclasses
import datetime as dt
import pathlib
import sys
import threading
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import _root  # noqa: E402,F401  (engine/ on sys.path)
from test_packets import GH_URL, PDF, REPORT, TS, PacketBase  # noqa: E402

import repo  # noqa: E402
import repo_packets  # noqa: E402
from automation import Automation  # noqa: E402

EMPLOYER = "Example Research Institute"
GH_URL_B = "https://job-boards.greenhouse.io/example-research/jobs/1234500002"
LEVER_URL = "https://jobs.lever.co/example-research/0a1b2c3d-0000-4000-8000-000000000001"
WD_URL = "https://example.wd5.myworkdayjobs.com/en-US/External/job/Remote/Data-Analyst_R-0001"
ON = Automation(True, 2, "browser")
OFF = Automation(False, 5, "none")
STAMP = "%Y-%m-%dT%H:%M:%SZ"


def _parse(stamp: str) -> dt.datetime:
    return dt.datetime.strptime(stamp, STAMP).replace(tzinfo=dt.timezone.utc)


class ApprovalBase(PacketBase):
    def setUp(self):
        super().setUp()
        self.repo.update("employers", self.emp["id"], {"name": EMPLOYER})
        self._n = 0

    def packet(self, url=GH_URL):
        """A ready packet on a new posting of the persona employer."""
        self._n += 1
        post = self.repo.create("postings", {"employer_id": self.emp["id"], "title": f"Research Analyst {self._n}",
                                             "url": url, "status": "tailoring"})
        return self.save(post["id"], apply_url=url)

    def approved(self, url=GH_URL, automation=ON):
        return self.repo.approve_packet(self.packet(url)["id"], automation=automation)

    def code(self, call, error=repo.ConflictError) -> repo.RepoError:
        with self.assertRaises(error) as cm:
            call()
        return cm.exception

    def last_packet_event(self):
        return self.events("packet")[-1]


class ApproveTest(ApprovalBase):
    def test_approve_sets_status_and_event(self):
        pk = self.packet()
        out = self.repo.approve_packet(pk["id"], automation=ON)
        self.assertEqual(out["status"], "approved")
        self.assertRegex(out["approved_at"], TS)
        self.assertIsNone(out["auto_claimed_at"])
        self.assertEqual(out["employer"], EMPLOYER)
        ev = self.last_packet_event()
        self.assertEqual((ev["summary"], ev["actor"], ev["posting_id"]),
                         ("packet approved for auto-submit by the user", "user", pk["posting_id"]))

    def test_approve_refused_when_off(self):
        pk = self.packet()
        err = self.code(lambda: self.repo.approve_packet(pk["id"], automation=OFF))
        self.assertEqual(err.code, "auto_submit_off")
        bad = Automation(False, 5, "none", problem="automation.daily_cap: must be a whole number from 1 to 10")
        err = self.code(lambda: self.repo.approve_packet(pk["id"], automation=bad))
        self.assertEqual(err.code, "auto_submit_off")
        self.assertIn("automation.daily_cap: must be a whole number from 1 to 10", str(err))
        self.assertEqual(self.repo.packet_view(pk["id"])["status"], "ready")
        self.assertEqual(self.repo.packet_view(pk["id"])["approved_at"], None)

    def test_approve_refused_for_workday(self):
        pk = self.packet(WD_URL)
        self.assertEqual(pk["ats"], "workday")
        self.assertEqual(self.code(lambda: self.repo.approve_packet(pk["id"], automation=ON)).code, "auto_submit_ats")
        self.assertEqual(self.repo.packet_view(pk["id"])["status"], "ready")

    def test_approve_refused_when_submitted(self):
        pk = self.packet()
        self.repo.submit_packet(pk["id"])
        err = self.code(lambda: self.repo.approve_packet(pk["id"], automation=ON))
        self.assertEqual(err.code, "packet_closed")
        self.assertIn("submitted", str(err))
        approved = self.approved()
        self.assertEqual(self.code(lambda: self.repo.approve_packet(approved["id"], automation=ON)).code,
                         "packet_closed")
        self.code(lambda: self.repo.approve_packet(999, automation=ON), repo.NotFoundError)

    def test_approve_refused_when_resume_changed(self):
        pk = self.packet()
        with self.repo.frozen_resume(pk).open("ab") as f:
            f.write(b"x")
        self.assertEqual(self.code(lambda: self.repo.approve_packet(pk["id"], automation=ON)).code,
                         "resume_sha_mismatch")
        self.assertEqual(self.repo.packet_view(pk["id"])["status"], "ready")

    def test_prefill_keeps_approved(self):
        pk = self.approved()
        out = self.repo.mark_prefilled(pk["id"], REPORT)
        self.assertEqual(out["status"], "approved")
        view = self.repo.packet_view(pk["id"])
        self.assertEqual((view["status"], view["runs"]), ("approved", 1))
        self.assertRegex(view["prefilled_at"], TS)
        self.assertEqual(view["approved_at"], pk["approved_at"])

    def test_revoke_returns_to_prefilled_or_ready(self):
        plain = self.approved()
        back = self.repo.revoke_packet(plain["id"])
        self.assertEqual((back["status"], back["approved_at"]), ("ready", None))
        ev = self.last_packet_event()
        self.assertEqual((ev["summary"], ev["actor"]), ("packet approval revoked", "user"))
        filled = self.packet(LEVER_URL)
        self.repo.mark_prefilled(filled["id"], REPORT)
        self.repo.approve_packet(filled["id"], automation=ON)
        self.repo.claim_auto_submit(filled["id"], automation=ON)
        back = self.repo.revoke_packet(filled["id"])
        self.assertEqual((back["status"], back["approved_at"], back["auto_claimed_at"]), ("prefilled", None, None))
        self.assertEqual(self.repo.auto_used_today(), 1)                 # D4: a used slot is never given back
        err = self.code(lambda: self.repo.revoke_packet(filled["id"]))
        self.assertEqual(err.code, "not_approved")
        self.assertIn("prefilled", str(err))

    def test_abandon_approved(self):
        pk = self.approved()
        out = self.repo.abandon_packet(pk["posting_id"], "role filled")
        self.assertEqual(out["status"], "abandoned")
        self.assertEqual(self.code(lambda: self.repo.claim_auto_submit(pk["id"], automation=ON)).code, "not_approved")


class ClaimTest(ApprovalBase):
    def test_claim_counts_and_caps(self):
        a, b, c = self.approved(), self.approved(LEVER_URL), self.approved(GH_URL_B)
        first = self.repo.claim_auto_submit(a["id"], automation=ON)
        self.assertEqual(first, {"packet_id": a["id"], "claimed_at": first["claimed_at"], "used_today": 1,
                                 "daily_cap": 2, "already_claimed": False})
        self.assertRegex(first["claimed_at"], TS)
        self.assertEqual(self.repo.packet_view(a["id"])["auto_claimed_at"], first["claimed_at"])
        ev = self.last_packet_event()
        self.assertEqual((ev["summary"], ev["actor"], ev["posting_id"]),
                         ("auto-submit claimed: 1 of 2 today (greenhouse)", "extension", a["posting_id"]))
        second = self.repo.claim_auto_submit(b["id"], automation=ON)
        self.assertEqual(second["used_today"], 2)
        self.assertEqual(self.last_packet_event()["summary"], "auto-submit claimed: 2 of 2 today (lever)")
        err = self.code(lambda: self.repo.claim_auto_submit(c["id"], automation=ON))
        self.assertEqual(err.code, "daily_cap")
        self.assertEqual(str(err), "daily cap reached: 2 of 2 used today")
        self.assertIsNone(self.repo.packet_view(c["id"])["auto_claimed_at"])
        self.assertEqual(self.repo.auto_used_today(), 2)

    def test_claim_again_same_day_is_free(self):
        a = self.approved()
        first = self.repo.claim_auto_submit(a["id"], automation=ON)
        events = len(self.events("packet"))
        again = self.repo.claim_auto_submit(a["id"], automation=ON)
        self.assertEqual(again, {**first, "already_claimed": True})
        self.assertEqual(len(self.events("packet")), events)
        self.assertEqual(self.repo.auto_used_today(), 1)

    def test_claim_needs_approved(self):
        pk = self.packet()
        err = self.code(lambda: self.repo.claim_auto_submit(pk["id"], automation=ON))
        self.assertEqual(err.code, "not_approved")
        self.assertIn("ready", str(err))
        self.assertIsNone(self.repo.packet_view(pk["id"])["auto_claimed_at"])
        self.code(lambda: self.repo.claim_auto_submit(999, automation=ON), repo.NotFoundError)

    def test_claim_refused_when_off(self):
        pk = self.approved()
        self.assertEqual(self.code(lambda: self.repo.claim_auto_submit(pk["id"], automation=OFF)).code,
                         "auto_submit_off")
        self.assertEqual(self.repo.auto_used_today(), 0)

    def test_claim_refused_when_resume_changed(self):
        pk = self.approved()
        with self.repo.frozen_resume(pk).open("ab") as f:
            f.write(b"x")
        self.assertEqual(self.code(lambda: self.repo.claim_auto_submit(pk["id"], automation=ON)).code,
                         "resume_sha_mismatch")
        self.assertEqual(self.repo.auto_used_today(), 0)

    def test_claim_after_rebuild_is_refused(self):
        pk = self.approved()
        self.repo.claim_auto_submit(pk["id"], automation=ON)
        rebuilt = self.save(pk["posting_id"])
        self.assertEqual((rebuilt["id"], rebuilt["status"]), (pk["id"], "ready"))
        self.assertIsNone(rebuilt["approved_at"])
        self.assertIsNone(rebuilt["auto_claimed_at"])
        self.assertEqual(self.code(lambda: self.repo.claim_auto_submit(pk["id"], automation=ON)).code,
                         "not_approved")

    def test_rebuild_keeps_used_slot(self):
        """Fix round 1, I1 (D4): rebuilding and re-approving a claimed packet does not give its slot back."""
        a, b = self.approved(), self.approved(LEVER_URL)
        self.repo.claim_auto_submit(a["id"], automation=ON)
        self.save(a["posting_id"])
        self.repo.approve_packet(a["id"], automation=ON)
        self.assertEqual(self.repo.auto_used_today(), 1)
        again = self.repo.claim_auto_submit(a["id"], automation=ON)
        self.assertEqual((again["already_claimed"], again["used_today"]), (False, 2))
        self.assertEqual(self.repo.auto_used_today(), 2)
        self.assertEqual(self.code(lambda: self.repo.claim_auto_submit(b["id"], automation=ON)).code, "daily_cap")
        self.assertEqual(self.repo.auto_used_today(), 2)

    def test_revoke_and_reapprove_allows_one_more_claim(self):
        """R12: the user allows another attempt by revoking and approving again; it uses a new slot."""
        a = self.approved()
        self.repo.claim_auto_submit(a["id"], automation=ON)
        self.assertTrue(self.repo.claim_auto_submit(a["id"], automation=ON)["already_claimed"])
        self.repo.revoke_packet(a["id"])
        self.assertIsNone(self.repo.packet_view(a["id"])["auto_claimed_at"])
        self.repo.approve_packet(a["id"], automation=ON)
        again = self.repo.claim_auto_submit(a["id"], automation=ON)
        self.assertEqual((again["already_claimed"], again["used_today"]), (False, 2))
        self.assertEqual(self.repo.auto_used_today(), 2)

    def test_local_day_bounds(self):
        start, end = repo_packets.local_day_bounds(dt.datetime(2026, 12, 3, 12, 0).astimezone())
        self.assertEqual(_parse(start).astimezone().replace(tzinfo=None), dt.datetime(2026, 12, 3))
        self.assertEqual(_parse(end).astimezone().replace(tzinfo=None), dt.datetime(2026, 12, 4))
        midnight = _parse(end)
        self.assertEqual(repo_packets.local_day_bounds(midnight)[0], end)
        before = midnight - dt.timedelta(seconds=1)
        a, b = self.approved(), self.approved(LEVER_URL)
        claim = self.repo.claim_auto_submit(a["id"], automation=ON, now=before)
        self.assertEqual(claim["claimed_at"], before.strftime(STAMP))
        self.assertEqual(self.repo.auto_used_today(before), 1)
        self.assertEqual(self.repo.auto_used_today(midnight), 0)
        self.assertEqual(self.repo.claim_auto_submit(b["id"], automation=ON, now=midnight)["used_today"], 1)
        events = len(self.events("packet"))
        # R12: pressed yesterday is pressed: an earlier-day claim is never re-claimed as new.
        again = self.repo.claim_auto_submit(a["id"], automation=ON, now=midnight)
        self.assertEqual((again["already_claimed"], again["used_today"]), (True, 1))
        self.assertEqual(again["claimed_at"], claim["claimed_at"])
        self.assertEqual(self.repo.auto_used_today(midnight), 1)
        self.assertEqual(len(self.events("packet")), events)

    def test_claim_race_two_threads(self):
        cap1 = Automation(True, 1, "browser")
        a, b = self.approved(automation=cap1), self.approved(LEVER_URL, automation=cap1)
        other = repo.Repo(self.repo.db_path, sent_dir=self.repo.sent_dir, packets_dir=self.repo.packets_dir,
                          jd_dir=self.repo.jd_dir, out_dir=self.repo.out_dir)
        barrier = threading.Barrier(2)
        results = []

        def claim(r, packet_id):
            barrier.wait()
            try:
                r.claim_auto_submit(packet_id, automation=cap1)
                results.append("ok")
            except repo.ConflictError as e:
                results.append(e.code)

        threads = [threading.Thread(target=claim, args=(self.repo, a["id"])),
                   threading.Thread(target=claim, args=(other, b["id"]))]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sorted(results), ["daily_cap", "ok"])
        self.assertEqual(self.repo.auto_used_today(), 1)


class SubmitModeTest(ApprovalBase):
    def test_auto_submit_needs_claim(self):
        pk = self.approved()
        err = self.code(lambda: self.repo.submit_packet(pk["id"], mode="auto"))
        self.assertEqual(err.code, "not_claimed")
        ready = self.packet(LEVER_URL)
        self.assertEqual(self.code(lambda: self.repo.submit_packet(ready["id"], mode="auto")).code, "not_claimed")
        self.code(lambda: self.repo.submit_packet(pk["id"], mode="robot"), repo.ValidationError)
        self.assertEqual(self.repo.count("applications"), 0)
        self.assertEqual(self.repo.packet_view(pk["id"])["status"], "approved")

    def test_auto_submit_logs_mode(self):
        pk = self.approved()
        self.repo.claim_auto_submit(pk["id"], automation=ON)
        out = self.repo.submit_packet(pk["id"], url=GH_URL, mode="auto")
        self.assertEqual((out["status"], out["already_submitted"]), ("submitted", False))
        view = self.repo.packet_view(pk["id"])
        self.assertEqual((view["status"], view["submit_mode"]), ("submitted", "auto"))
        app = self.repo.get("applications", out["application_id"])
        self.assertEqual(app["posting_id"], pk["posting_id"])
        self.assertEqual((self.dir / out["sent_copy"]).read_bytes(), PDF)
        self.assertEqual(self.repo.get("postings", pk["posting_id"])["status"], "applied")
        self.assertEqual(self.repo.submit_packet(pk["id"], mode="auto")["already_submitted"], True)

    def test_manual_submit_from_approved(self):
        pk = self.approved()
        out = self.repo.submit_packet(pk["id"])
        self.assertEqual(out["status"], "submitted")
        self.assertEqual(self.repo.packet_view(pk["id"])["submit_mode"], "manual")


class DigestTest(ApprovalBase):
    def test_digest_groups(self):
        approved = self.approved()
        ready_gh = self.packet(GH_URL_B)
        filled_lever = self.packet(LEVER_URL)
        self.repo.mark_prefilled(filled_lever["id"], REPORT)
        workday = self.packet(WD_URL)
        self.repo.submit_packet(self.packet()["id"])
        self.repo.abandon_packet(self.packet()["posting_id"])     # abandoned: never listed
        self.repo.claim_auto_submit(approved["id"], automation=ON)
        digest = self.repo.approval_digest(ON)
        self.assertEqual(digest["automation"], dataclasses.asdict(ON))
        self.assertEqual((digest["used_today"], digest["remaining"]), (1, 1))
        ids = {k: [p["id"] for p in digest[k]] for k in ("approved", "approvable", "fill_only")}
        self.assertEqual(ids, {"approved": [approved["id"]], "approvable": [filled_lever["id"], ready_gh["id"]],
                               "fill_only": [workday["id"]]})
        self.assertEqual(digest["approved"][0]["employer"], EMPLOYER)

    def test_automation_for(self):
        a, b = self.approved(), self.approved(LEVER_URL)
        ready = self.packet(GH_URL_B)
        cap1 = Automation(True, 1, "browser")
        self.assertEqual(self.repo.automation_for(self.repo.packet_view(a["id"]), cap1),
                         {"auto_submit": True, "daily_cap": 1, "used_today": 0, "eligible": True})
        self.assertFalse(self.repo.automation_for(ready, cap1)["eligible"])
        self.assertFalse(self.repo.automation_for(self.repo.packet_view(a["id"]), OFF)["eligible"])
        self.repo.claim_auto_submit(a["id"], automation=cap1)
        # R12: a claimed packet is never eligible again under this approval, even with slots free.
        self.assertFalse(self.repo.automation_for(self.repo.packet_view(a["id"]), cap1)["eligible"])
        self.assertFalse(self.repo.automation_for(self.repo.packet_view(a["id"]), Automation(True, 5, "browser"))
                         ["eligible"])
        self.assertEqual(self.repo.automation_for(self.repo.packet_view(b["id"]), cap1),
                         {"auto_submit": True, "daily_cap": 1, "used_today": 1, "eligible": False})

    def test_finish_packets(self):
        prefilled = self.packet()
        self.repo.mark_prefilled(prefilled["id"], REPORT)
        approved_filled = self.approved(LEVER_URL)
        self.repo.mark_prefilled(approved_filled["id"], REPORT)
        self.approved(GH_URL_B)           # approved, never filled: not listed
        self.packet()                     # ready: not listed
        self.assertEqual(sorted(p["id"] for p in self.repo.finish_packets()),
                         sorted([prefilled["id"], approved_filled["id"]]))


class AppliedPostingTest(ApprovalBase):
    """R15 (final review C1): a posting with an applications row, or status applied / closed, closes its packet for
    approval, claim and auto-submit, even when the packet itself still says approved."""
    CLOSED = "posting #{} is already applied; PURA will not submit it again"

    def log_by_hand(self, pk):
        self.repo.log_send(pk["posting_id"], self.pdf, actor="user")       # Resumes page / ct.py sent

    def test_claim_refused_after_hand_logged_send(self):
        pk = self.approved()
        self.log_by_hand(pk)
        self.assertEqual(self.repo.packet_view(pk["id"])["status"], "approved")          # _log_send is unchanged
        err = self.code(lambda: self.repo.claim_auto_submit(pk["id"], automation=ON))
        self.assertEqual((err.code, str(err)), ("packet_closed", self.CLOSED.format(pk["posting_id"])))
        self.assertEqual(self.repo.auto_used_today(), 0)
        self.assertIsNone(self.repo.packet_view(pk["id"])["auto_claimed_at"])
        self.assertFalse(self.repo.automation_for(self.repo.packet_view(pk["id"]), ON)["eligible"])

    def test_claim_refused_on_closed_posting(self):
        pk = self.approved()
        self.repo.update("postings", pk["posting_id"], {"status": "closed"})
        self.assertEqual(self.code(lambda: self.repo.claim_auto_submit(pk["id"], automation=ON)).code,
                         "packet_closed")
        self.assertFalse(self.repo.automation_for(self.repo.packet_view(pk["id"]), ON)["eligible"])

    def test_approve_refused_after_hand_logged_send(self):
        pk = self.packet()
        self.log_by_hand(pk)
        err = self.code(lambda: self.repo.approve_packet(pk["id"], automation=ON))
        self.assertEqual((err.code, str(err)), ("packet_closed", self.CLOSED.format(pk["posting_id"])))
        self.assertEqual(self.repo.packet_view(pk["id"])["status"], "ready")
        other = self.packet(LEVER_URL)
        self.repo.update("postings", other["posting_id"], {"status": "applied"})
        self.assertEqual(self.code(lambda: self.repo.approve_packet(other["id"], automation=ON)).code,
                         "packet_closed")
        self.assertEqual(self.repo.packet_view(other["id"])["status"], "ready")

    def test_digest_leaves_out_applied_postings(self):
        approved, waiting, closed = self.approved(), self.packet(GH_URL_B), self.packet(LEVER_URL)
        keep = self.packet(WD_URL)
        self.log_by_hand(approved)
        self.log_by_hand(waiting)
        self.repo.update("postings", closed["posting_id"], {"status": "closed"})
        digest = self.repo.approval_digest(ON)
        self.assertEqual({k: [p["id"] for p in digest[k]] for k in ("approved", "approvable", "fill_only")},
                         {"approved": [], "approvable": [], "fill_only": [keep["id"]]})


class PressHistoryTest(ApprovalBase):
    """R17 (final review I2): auto_claims is the press history; revoke and rebuild keep it, so the user is warned."""

    def local(self, stamp):
        return _parse(stamp).astimezone().strftime("%Y-%m-%d %H:%M")

    def test_last_pressed_at_survives_revoke_and_rebuild(self):
        pk = self.approved()
        self.assertIsNone(self.repo.last_pressed_at(pk["id"]))
        self.assertIsNone(self.repo.packet_view(pk["id"])["pressed_at"])
        first = self.repo.claim_auto_submit(pk["id"], automation=ON)["claimed_at"]
        self.repo.revoke_packet(pk["id"])
        self.assertEqual(self.repo.last_pressed_at(pk["id"]), first)
        self.assertEqual(self.repo.packet_view(pk["id"])["pressed_at"], first)
        self.repo.approve_packet(pk["id"], automation=ON)
        later = dt.datetime.now().astimezone() + dt.timedelta(seconds=5)
        second = self.repo.claim_auto_submit(pk["id"], automation=ON, now=later)["claimed_at"]
        self.save(pk["posting_id"])                                   # rebuilt: approval and claim cleared
        self.assertEqual(self.repo.last_pressed_at(pk["id"]), second)
        self.assertIsNone(self.repo.last_pressed_at(999))

    def test_digest_warns_on_pressed_packets(self):
        pressed, approved_pressed, fresh = self.approved(), self.approved(LEVER_URL), self.approved(GH_URL_B)
        stamp = self.repo.claim_auto_submit(pressed["id"], automation=ON)["claimed_at"]
        self.repo.revoke_packet(pressed["id"])
        self.repo.claim_auto_submit(approved_pressed["id"], automation=ON)
        digest = self.repo.approval_digest(ON)
        notes = {p["id"]: p["pressed_note"] for k in ("approved", "approvable") for p in digest[k]}
        self.assertEqual(notes[pressed["id"]], f"PURA pressed Submit on {self.local(stamp)}; no confirmation logged. "
                                               "Check the employer's site before approving again.")
        self.assertTrue(notes[approved_pressed["id"]].startswith("PURA pressed Submit on "))
        self.assertIsNone(notes[fresh["id"]])

if __name__ == "__main__":
    unittest.main()
