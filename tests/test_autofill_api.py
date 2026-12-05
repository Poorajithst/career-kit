#!/usr/bin/env python3
"""Tests for the autofill API (autofill-contract.md 3.1-3.6): one method per contract row. Temp database, temp
packets/, jd/, out/ and sent/ folders, and a temp copy of the contract 11.1 profile. Never the real tracker files.

Run from career/:  python3 -m unittest tracker/test_autofill_api.py -v
"""
import hashlib
import pathlib
import sys
import tempfile
import unittest
import urllib.parse

import yaml

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import _root  # noqa: E402,F401  (engine/ on sys.path)
import paths  # noqa: E402
from _persona import init_repo  # noqa: E402

import repo  # noqa: E402
from test_autofill import PROFILE  # noqa: E402  (contract 11.1, verbatim)
from test_packets import GH_URL, GH_URL_2, PDF, REPORT  # noqa: E402
from web import create_app, security  # noqa: E402

BASE = "http://127.0.0.1:5057"
PDF_SHA = hashlib.sha256(PDF).hexdigest()
UNAUTHORIZED = {"ok": False, "data": None, "error": {
    "code": "unauthorized", "message": "send the header 'Authorization: Bearer <token>'; the token is in me/.api_token"}}
CANDIDATE_KEYS = {"packet_id", "posting_id", "employer", "title", "status", "ats", "prepared_at"}


class ApiBase(unittest.TestCase):
    """Temp DB, folders, profile and both tokens: the full API token and the scoped autofill token (contract 1, v1.1)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = self.dir = pathlib.Path(self.tmp.name)
        self.out = d / "out"
        self.out.mkdir()
        dirs = {"sent_dir": d / "sent", "packets_dir": d / "packets", "jd_dir": d / "jd", "out_dir": self.out}
        self.repo = repo.Repo(d / "t.db", **dirs)
        init_repo(self.repo)
        self.profile = d / "profile.yaml"
        self.write_profile(PROFILE)
        self.scoped_file = d / ".autofill_token"
        self.scoped = security.write_token(self.scoped_file)
        self.app = create_app(db_path=self.repo.db_path, testing=True, port=5057, profile_path=self.profile,
                              autofill_token_path=self.scoped_file, settings_path=d / "settings.yaml", **dirs)
        self.client = self.app.test_client()
        self.token = self.app.config["API_TOKEN"]
        self.bodies = []
        self.emp = self.repo.create("employers", {"name": "Example Co"})
        self.post = self.repo.create("postings", {"employer_id": self.emp["id"], "title": "Analyst, Data", "url": GH_URL})
        (self.out / "resume.pdf").write_bytes(PDF)
        self.jd = d / "jd.txt"
        self.jd.write_text("JD", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def write_profile(self, obj):
        self.profile.write_text(yaml.safe_dump(obj, sort_keys=False), encoding="utf-8")

    def save(self, posting_id=None, url=GH_URL, **kw):
        return self.repo.save_packet(posting_id or self.post["id"], self.out / "resume.pdf", apply_url=url,
                                     jd=self.jd, **kw)

    def api(self, method, path, json=None, token=True, data=None):
        """token: True = the full API token, a string = that token, False = none."""
        bearer = self.token if token is True else token
        headers = {"Authorization": f"Bearer {bearer}"} if bearer else {}
        if data is not None:
            headers["Content-Type"] = "application/json"
        r = self.client.open(path, method=method, json=json, data=data, headers=headers, base_url=BASE)
        self.bodies.append(r.get_data(as_text=True))
        return r

    def match(self, url, packet_id=None):
        q = "url=" + urllib.parse.quote(url, safe="") + (f"&packet_id={packet_id}" if packet_id is not None else "")
        return self.api("GET", f"/api/v1/packets/match?{q}")

    def assert_error(self, r, status, code, data=None):
        body = r.get_json()
        self.assertEqual((r.status_code, body["ok"], body["error"]["code"]), (status, False, code), body)
        self.assertEqual(body["data"], data)
        return body

    def assert_no_token(self):
        self.assertTrue(self.bodies)
        for body in self.bodies:
            self.assertNotIn(self.token, body)
            self.assertNotIn(self.scoped, body)


class AutofillApiTest(ApiBase):
    # ---- tests -------------------------------------------------------------------------------------------------
    def test_auth_required_on_all_new_endpoints(self):
        pk = self.save()
        for method, path in (("GET", "/api/v1/profile"), ("GET", f"/api/v1/packets/match?url={GH_URL}"),
                             ("GET", f"/api/v1/packets/{pk['id']}/resume"),
                             ("POST", f"/api/v1/packets/{pk['id']}/prefilled"),
                             ("POST", f"/api/v1/packets/{pk['id']}/submitted")):
            with self.subTest(path=path):
                r = self.api(method, path, json=REPORT if method == "POST" else None, token=False)
                self.assertEqual((r.status_code, r.get_json()), (401, UNAUTHORIZED))
                self.assertEqual(r.headers["WWW-Authenticate"], 'Bearer realm="career-campaign"')
        self.assertEqual(self.repo.count("applications"), 0)
        self.assert_no_token()

    def test_profile_200_and_409s(self):
        r = self.api("GET", "/api/v1/profile")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["data"], PROFILE)
        self.assertEqual(r.get_json()["data"]["firstName"], "Jordan")
        self.write_profile({**PROFILE, "approved": False})
        self.assert_error(self.api("GET", "/api/v1/profile"), 409, "profile_not_approved")
        self.write_profile({**PROFILE, "race": 0})
        self.assert_error(self.api("GET", "/api/v1/profile"), 409, "profile_invalid")
        self.profile.unlink()
        self.assert_error(self.api("GET", "/api/v1/profile"), 409, "profile_invalid")
        self.assert_no_token()

    def test_match_order_of_checks(self):
        self.write_profile({**PROFILE, "approved": False})
        self.assert_error(self.api("GET", "/api/v1/packets/match"), 400, "validation")
        self.assert_error(self.match("ftp://x"), 400, "validation")
        self.assert_error(self.match("x" * 2049), 400, "validation")
        self.assert_error(self.match(GH_URL), 409, "profile_not_approved")
        self.assert_no_token()

    def test_match_200_shape(self):
        pk = self.save(answers={"standard": {"salaryMin": "98000"},
                                "custom": [{"match": "Are you open to working in-person", "answer": "Yes"}]})
        r = self.match(GH_URL_2)
        self.assertEqual(r.status_code, 200, r.get_json())
        data = r.get_json()["data"]
        self.assertEqual(set(data), {"packet", "profile", "answers", "automation"})
        self.assertEqual(data["packet"], {
            "id": pk["id"], "posting_id": self.post["id"], "status": "ready", "ats": "greenhouse", "generic": False,
            "employer": "Example Co", "title": "Analyst, Data", "apply_url": GH_URL,
            "match_key": "greenhouse/1234500001", "account_email": None, "prepared_at": pk["prepared_at"],
            "prefilled_at": None, "approved_at": None, "pressed_at": None,
            "resume": {"filename": "resume.pdf", "sha256": PDF_SHA, "size": 13, "url": f"/api/v1/packets/{pk['id']}/resume"}})
        self.assertEqual(data["automation"], {"auto_submit": False, "daily_cap": 5, "used_today": 0,
                                              "eligible": False})
        for key in ("approved", "version", "standard", "custom"):
            self.assertNotIn(key, data["profile"])
        self.assertEqual(data["profile"]["education"], PROFILE["education"])
        self.assertEqual(data["answers"]["standard"], {**PROFILE["standard"], "salaryMin": "98000"})
        self.assertEqual(data["answers"]["custom"], [{"match": "are you open to working in-person", "answer": "Yes"}])
        self.assert_no_token()

    def test_match_404s(self):
        self.assert_error(self.match("https://jobs.lever.co/acme/nothing"), 404, "no_packet")
        pk = self.save()
        self.repo.submit_packet(pk["id"])
        body = self.assert_error(self.match(GH_URL), 404, "no_open_packet")
        self.assertIn(f"packet #{pk['id']}", body["error"]["message"])
        self.assertIn("submitted", body["error"]["message"])
        self.assert_no_token()

    def test_match_ambiguous_and_pick(self):
        first = self.save()
        other = self.repo.create("postings", {"employer_id": self.emp["id"], "title": "Analyst, Data (Seattle)"})
        second = self.save(other["id"], url=GH_URL_2)
        self.repo.mark_prefilled(second["id"], REPORT)
        r = self.match(GH_URL)
        body = r.get_json()
        self.assertEqual((r.status_code, body["ok"], body["error"]["code"]), (409, False, "ambiguous_match"))
        self.assertEqual(set(body["data"]), {"candidates"})
        cands = body["data"]["candidates"]
        self.assertEqual(len(cands), 2)
        self.assertEqual([set(c) for c in cands], [CANDIDATE_KEYS, CANDIDATE_KEYS])
        self.assertEqual(body["error"]["message"], "2 packets match this page; pick one")
        stamps = [c["prepared_at"] for c in cands]
        self.assertEqual(stamps, sorted(stamps, reverse=True))
        self.assertEqual({c["packet_id"] for c in cands}, {first["id"], second["id"]})
        self.assertEqual(next(c for c in cands if c["packet_id"] == second["id"])["status"], "prefilled")
        r = self.match(GH_URL, packet_id=first["id"])
        self.assertEqual((r.status_code, r.get_json()["data"]["packet"]["id"]), (200, first["id"]))
        third_post = self.repo.create("postings", {"employer_id": self.emp["id"], "title": "Elsewhere"})
        third = self.save(third_post["id"], url="https://jobs.lever.co/acme/abc")
        self.assert_error(self.match(GH_URL, packet_id=third["id"]), 404, "no_packet")
        self.assert_error(self.match(GH_URL, packet_id="x"), 404, "no_packet")
        self.assert_no_token()

    # ---- site match (kit-1.5, finding F2): a packet saved with the job page, opened on the site's apply form ----
    JOB_PAGE = "https://careers.example.com/us/en/job/R1001/Data-Analyst"
    APPLY_STEP = "https://careers.example.com/us/en/apply?jobSeqNo=EXR1001EXTERNAL&step=1&stepname=personalInformation"

    def test_site_match_offers_open_packet_on_same_host_as_a_pick(self):
        pk = self.save(url=self.JOB_PAGE)
        r = self.match(self.APPLY_STEP)
        body = r.get_json()
        self.assertEqual((r.status_code, body["ok"], body["error"]["code"]), (409, False, "ambiguous_match"))
        cands = body["data"]["candidates"]
        self.assertEqual(([c["packet_id"] for c in cands], set(cands[0])), ([pk["id"]], CANDIDATE_KEYS))
        self.assertEqual(body["error"]["message"], "no packet has this page's address; 1 open packet on "
                                                   "careers.example.com: pick the one you are applying to")
        self.assert_no_token()

    def test_site_match_pick_serves_packet_never_eligible_for_auto_submit(self):
        pk = self.save(url=self.JOB_PAGE)
        r = self.match(self.APPLY_STEP, packet_id=pk["id"])
        data = r.get_json()["data"]
        self.assertEqual((r.status_code, data["packet"]["id"]), (200, pk["id"]))
        self.assertFalse(data["automation"]["eligible"])

    def test_site_match_lists_every_open_packet_on_the_host_and_skips_closed_ones(self):
        first = self.save(url=self.JOB_PAGE)
        other = self.repo.create("postings", {"employer_id": self.emp["id"], "title": "Analyst, Ops"})
        second = self.save(other["id"], url="https://careers.example.com/us/en/job/R1002/Ops-Analyst")
        done_post = self.repo.create("postings", {"employer_id": self.emp["id"], "title": "Analyst, Old"})
        done = self.save(done_post["id"], url="https://careers.example.com/us/en/job/R0999/Old")
        self.repo.abandon_packet(done_post["id"], reason="test")
        body = self.match(self.APPLY_STEP).get_json()
        self.assertEqual(body["error"]["code"], "ambiguous_match")
        self.assertEqual({c["packet_id"] for c in body["data"]["candidates"]}, {first["id"], second["id"]})
        self.assertIn("2 open packets on careers.example.com", body["error"]["message"])
        self.assert_error(self.match(self.APPLY_STEP, packet_id=done["id"]), 404, "no_packet")

    def test_site_match_never_crosses_hosts(self):
        pk = self.save(url=self.JOB_PAGE)
        self.assert_error(self.match("https://careers.example.org/us/en/apply?jobSeqNo=EXR1001EXTERNAL"), 404,
                          "no_packet")
        self.assert_error(self.match("https://careers.example.org/apply", packet_id=pk["id"]), 404, "no_packet")

    def test_site_match_not_used_when_a_packet_has_the_page_key(self):
        closed = self.save()                                   # GH_URL, key greenhouse/1234500001
        self.repo.abandon_packet(self.post["id"], reason="test")
        other = self.repo.create("postings", {"employer_id": self.emp["id"], "title": "Analyst, Other"})
        self.save(other["id"], url="https://job-boards.greenhouse.io/example-research/jobs/1234500077")
        self.assert_error(self.match(GH_URL), 404, "no_open_packet")

    def test_resume_200_headers_and_409(self):
        pk = self.save()
        r = self.api("GET", f"/api/v1/packets/{pk['id']}/resume")
        self.assertEqual((r.status_code, r.data), (200, PDF))
        self.assertEqual(r.headers["X-Resume-SHA256"], PDF_SHA)
        self.assertTrue(r.headers["Content-Type"].startswith("application/pdf"))
        self.assertEqual(r.headers["Content-Disposition"], 'attachment; filename="resume.pdf"')
        self.assertEqual(r.headers["Cache-Control"], "no-store")
        with self.repo.frozen_resume(pk).open("ab") as f:
            f.write(b"x")
        body = self.assert_error(self.api("GET", f"/api/v1/packets/{pk['id']}/resume"), 409, "resume_sha_mismatch")
        self.assertIn(f"expected {PDF_SHA[:12]}", body["error"]["message"])
        self.repo.frozen_resume(pk).unlink()
        self.assert_error(self.api("GET", f"/api/v1/packets/{pk['id']}/resume"), 404, "resume_missing")
        self.assert_error(self.api("GET", "/api/v1/packets/999/resume"), 404, "not_found")

    def test_prefilled_hidden_reason_v1_2(self):
        """Contract v1.2: unmatched reason `hidden` (invisible fields the extension skipped) is accepted and stored."""
        pk = self.save()
        hidden = {"label": "utm_source", "category": None, "reason": "hidden"}
        r = self.api("POST", f"/api/v1/packets/{pk['id']}/prefilled", json={**REPORT, "unmatched": [hidden]})
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(self.repo.packet_view(pk["id"])["last_run"]["unmatched"], [hidden])
        bad = {**hidden, "reason": "invisible"}
        self.assert_error(self.api("POST", f"/api/v1/packets/{pk['id']}/prefilled", json={**REPORT, "unmatched": [bad]}),
                          400, "validation")
        self.assertEqual(self.repo.packet_view(pk["id"])["runs"], 1)

    def test_prefilled_contract_body(self):
        pk = self.save()
        r = self.api("POST", f"/api/v1/packets/{pk['id']}/prefilled", json=REPORT)
        data = r.get_json()["data"]
        self.assertEqual(r.status_code, 200)
        self.assertEqual(data, {"packet_id": pk["id"], "status": "prefilled", "prefilled_at": data["prefilled_at"],
                                "runs": 1})
        r = self.api("POST", f"/api/v1/packets/{pk['id']}/prefilled", json=REPORT)
        self.assertEqual((r.get_json()["data"]["runs"], r.get_json()["data"]["prefilled_at"]), (2, data["prefilled_at"]))
        self.assertEqual(self.repo.list("events", {"kind": "prefilled"})[0]["actor"], "extension")
        self.assert_error(self.api("POST", f"/api/v1/packets/{pk['id']}/prefilled", json={**REPORT, "filled": "x"}),
                          400, "validation")
        self.assert_error(self.api("POST", "/api/v1/packets/999/prefilled", json=REPORT), 404, "not_found")
        self.repo.abandon_packet(self.post["id"])
        self.assert_error(self.api("POST", f"/api/v1/packets/{pk['id']}/prefilled", json=REPORT), 409, "packet_closed")
        self.assert_no_token()

    def test_submitted_idempotent(self):
        pk = self.save()
        r1 = self.api("POST", f"/api/v1/packets/{pk['id']}/submitted", json={"url": GH_URL})
        first = r1.get_json()["data"]
        self.assertEqual(r1.status_code, 200)
        self.assertFalse(first["already_submitted"])
        self.assertEqual(first["sent_copy"], f"sent/{PDF_SHA[:12]}_resume.pdf")
        r2 = self.api("POST", f"/api/v1/packets/{pk['id']}/submitted", json={})
        self.assertEqual((r2.status_code, r2.get_json()["data"]), (200, {**first, "already_submitted": True}))
        self.assertEqual(self.repo.count("applications"), 1)
        self.assertEqual(self.repo.list("events", {"kind": "submitted"})[0]["actor"], "extension")
        self.assert_error(self.api("POST", f"/api/v1/packets/{pk['id']}/submitted", json={"url": "ftp://x"}),
                          400, "validation")
        self.assert_error(self.api("POST", f"/api/v1/packets/{pk['id']}/submitted", json={"x": 1}), 400, "validation")
        self.assert_no_token()

    def test_submitted_errors(self):
        pk = self.save()
        with self.repo.frozen_resume(pk).open("ab") as f:
            f.write(b"x")
        self.assert_error(self.api("POST", f"/api/v1/packets/{pk['id']}/submitted", json={}), 409, "resume_sha_mismatch")
        self.repo.frozen_resume(pk).unlink()
        self.assert_error(self.api("POST", f"/api/v1/packets/{pk['id']}/submitted", json={}), 404, "resume_missing")
        self.assert_error(self.api("POST", "/api/v1/packets/999/submitted", json={}), 404, "not_found")
        self.assertEqual(self.repo.count("applications"), 0)
        self.save()                                                   # rebuilt packet, then a hand-made application
        self.repo.create("applications", {"posting_id": self.post["id"]})
        body = self.assert_error(self.api("POST", f"/api/v1/packets/{pk['id']}/submitted", json={}), 409, "conflict")
        self.assertIn("fix by hand", body["error"]["message"])

    def test_generic_packet_writes_refused(self):
        self.save()
        body = self.assert_error(self.api("POST", "/api/v1/packets", json={"posting_id": self.post["id"]}), 400,
                                 "validation")
        self.assertIn("packets are written by ct.py packet", body["error"]["message"])
        self.assert_error(self.api("PATCH", "/api/v1/packets/1", json={"status": "submitted"}), 400, "validation")
        self.assert_error(self.api("DELETE", "/api/v1/packets/1"), 400, "validation")
        r = self.api("GET", "/api/v1/packets")
        self.assertEqual((r.status_code, len(r.get_json()["data"])), (200, 1))
        self.assertEqual(self.api("GET", "/api/v1/packets/1").status_code, 200)

    def test_generic_events_note_only(self):
        """Ruling R2: POST /api/v1/events adds notes only; PATCH and DELETE are refused."""
        r = self.api("POST", "/api/v1/events", json={"kind": "note", "actor": "claude", "summary": "hi"})
        self.assertEqual(r.status_code, 201)
        body = self.assert_error(self.api("POST", "/api/v1/events",
                                          json={"kind": "submitted", "actor": "extension", "summary": "forged"}),
                                 400, "event_kind_not_allowed")
        self.assertIn("note", body["error"]["message"])
        self.assert_error(self.api("PATCH", "/api/v1/events/1", json={"summary": "x"}), 400, "validation")
        self.assertEqual(self.repo.count("events"), 1)

    def test_token_never_in_responses(self):
        pk = self.save()
        self.match(GH_URL)
        self.api("GET", "/api/v1/profile")
        self.api("POST", f"/api/v1/packets/{pk['id']}/prefilled", json=REPORT)
        self.api("POST", f"/api/v1/packets/{pk['id']}/submitted", json={})
        self.api("GET", "/api/v1/packets/999/resume")
        self.api("GET", "/api/v1/profile", token=False)
        self.assertNotIn(self.token.encode(), self.api("GET", f"/api/v1/packets/{pk['id']}/resume").data)
        self.assert_no_token()

    def test_index_lists_new_endpoints(self):
        paths = {e["path"] for e in self.api("GET", "/api/v1").get_json()["data"]["endpoints"]}
        for p in ("/api/v1/profile", "/api/v1/packets/match?url=<tab url>[&packet_id=<id>]",
                  "/api/v1/packets/<id>/resume", "/api/v1/packets/<id>/prefilled", "/api/v1/packets/<id>/submitted"):
            self.assertIn(p, paths)


class AppDirsTest(unittest.TestCase):
    def test_create_app_dirs_from_env(self):
        import os
        with tempfile.TemporaryDirectory() as tmp:
            env = {"CT_PACKETS_DIR": f"{tmp}/p", "CT_JD_DIR": f"{tmp}/j", "CT_PROFILE": f"{tmp}/profile.yaml"}
            os.environ.update(env)
            try:
                app = create_app(db_path=f"{tmp}/t.db", testing=True, out_dir=f"{tmp}/o")
            finally:
                for k in env:
                    os.environ.pop(k, None)
            r = app.config["REPO"]
            self.assertEqual((str(r.packets_dir), str(r.jd_dir), str(r.out_dir)), (f"{tmp}/p", f"{tmp}/j", f"{tmp}/o"))
            self.assertEqual(str(app.config["PROFILE_PATH"]), f"{tmp}/profile.yaml")
            app2 = create_app(db_path=f"{tmp}/t.db", testing=True)
            self.assertEqual(app2.config["REPO"].packets_dir, paths.packets())
            self.assertEqual(app2.config["PROFILE_PATH"], paths.profile())


if __name__ == "__main__":
    unittest.main()
