#!/usr/bin/env python3
"""Fix round 1 (T9 security and code review) for the autofill API: query-id-only matches on a foreign host (M1,
contract v1.1 12(2)), the scoped autofill token (M3, contract v1.1 1), nested JSON and huge ids (L1, L2), the
/prefilled size cap (L3), generic event notes (L6) and the ct.py autofill-token command. Temp files only.

Run from career/:  python3 -m unittest tracker/test_autofill_security.py -v
"""
import json
import pathlib
import stat
import sys
import tempfile
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import _root  # noqa: E402,F401  (engine/ on sys.path)

from test_autofill_api import UNAUTHORIZED, ApiBase  # noqa: E402
from test_packets import GH_URL, REPORT  # noqa: E402
from web import create_app, security  # noqa: E402

EVIL = "https://evil-phish.example/apply?gh_jid=1234500001"
EX3 = "https://www.example.test/careers/jobs?gh_jid=1234500001"                       # contract 6, example 3
EX7 = "https://acme.example.test/careers/x?ashby_jid=0a1b2c3d-1111-4222-8333-444455556666"     # example 7
ASHBY = "https://jobs.ashbyhq.com/acme/0a1b2c3d-1111-4222-8333-444455556666/application"


class QueryIdHostTest(ApiBase):
    """A match made only through gh_jid / ashby_jid on a host that is neither the ATS's nor the packet's
    apply_url host is a 409 ambiguous_match with that one candidate; a packet_id re-call is 200."""

    def assert_confirm_needed(self, url, packet_id):
        r = self.match(url)
        body = self.assert_error(r, 409, "ambiguous_match", data=r.get_json()["data"])
        self.assertEqual([c["packet_id"] for c in body["data"]["candidates"]], [packet_id])
        r = self.match(url, packet_id=packet_id)
        self.assertEqual((r.status_code, r.get_json()["data"]["packet"]["id"]), (200, packet_id))

    def test_evil_phish_page_needs_a_pick(self):
        pk = self.save()
        self.assert_confirm_needed(EVIL, pk["id"])
        self.assert_confirm_needed("http://evil-phish.example/x?gh_jid=1234500001", pk["id"])
        self.assertIn("evil-phish.example", self.match(EVIL).get_json()["error"]["message"])

    def test_contract_examples_3_and_7_on_ats_apply_urls(self):
        gh = self.save()
        self.assert_confirm_needed(EX3, gh["id"])
        other = self.repo.create("postings", {"employer_id": self.emp["id"], "title": "Acme Analytics role"})
        ash = self.save(other["id"], url=ASHBY)
        self.assert_confirm_needed(EX7, ash["id"])

    def test_same_host_or_ats_host_is_200(self):
        pk = self.save(url=EX3)                       # the packet's apply_url is on the employer's own site
        for url in (EX3, "https://example.test/careers/jobs?gh_jid=1234500001&src=x",
                    "https://boards.greenhouse.io/embed/job_board?gh_jid=1234500001", GH_URL):
            with self.subTest(url=url):
                r = self.match(url)
                self.assertEqual((r.status_code, r.get_json()["data"]["packet"]["id"]), (200, pk["id"]))


class ScopedTokenTest(ApiBase):
    def autofill_calls(self, pk):
        return (("GET", "/api/v1/profile", None), ("GET", f"/api/v1/packets/match?url={GH_URL}", None),
                ("GET", f"/api/v1/packets/{pk['id']}/resume", None),
                ("POST", f"/api/v1/packets/{pk['id']}/prefilled", REPORT),
                ("POST", f"/api/v1/packets/{pk['id']}/submitted", {}))

    def test_endpoint_set_is_exactly_six(self):
        self.assertEqual(security.AUTOFILL_ENDPOINTS, {"api.profile", "api.match_packet", "api.packet_resume",
                                                        "api.packet_prefilled", "api.packet_submitted",
                                                        "api.packet_claim"})

    def test_scoped_token_works_on_the_six_endpoints_only(self):
        pk = self.save()
        for method, path, body in self.autofill_calls(pk):
            with self.subTest(path=path):
                self.assertEqual(self.api(method, path, json=body, token=self.scoped).status_code, 200)
        for method, path, body in (("GET", "/api/v1", None), ("GET", "/api/v1/postings", None),
                                   ("GET", "/api/v1/packets", None), ("GET", f"/api/v1/packets/{pk['id']}", None),
                                   ("POST", "/api/v1/events", {"kind": "note", "summary": "x"}),
                                   ("DELETE", "/api/v1/tasks/1", None), ("POST", "/api/v1/sweep", {}),
                                   ("GET", "/api/v1/nope/1/2", None), ("GET", "/api/v1/packets/1/prefilled", None),
                                   ("GET", f"/api/v1/packets/{pk['id']}/claim", None),
                                   ("POST", f"/api/v1/packets/{pk['id']}/approve", {})):
            with self.subTest(path=path, method=method):
                r = self.api(method, path, json=body, token=self.scoped)
                self.assertEqual((r.status_code, r.get_json()), (401, UNAUTHORIZED))
        notes = self.repo.list("events", {"kind": "note"})      # only the one connection note, no "x" from the 401 POST
        self.assertEqual([(n["actor"], n["summary"].startswith("Mira connected")) for n in notes], [("extension", True)])
        self.assertEqual(self.api("GET", "/api/v1/postings").status_code, 200)        # the full token still works
        self.assert_no_token()

    def test_full_token_still_works_on_autofill_endpoints(self):
        pk = self.save()
        for method, path, body in self.autofill_calls(pk):
            with self.subTest(path=path):
                self.assertEqual(self.api(method, path, json=body).status_code, 200)

    def test_rotation_missing_file_and_bad_tokens(self):
        from web import security
        self.assertEqual(self.api("GET", "/api/v1/profile", token=self.scoped).status_code, 200)
        new = security.write_token(self.scoped_file)                 # read per request: no restart needed
        self.assertEqual(self.api("GET", "/api/v1/profile", token=self.scoped).status_code, 401)
        self.assertEqual(self.api("GET", "/api/v1/profile", token=new).status_code, 200)
        for bad in (new[:-1], new + "x", "é" * 43, new.upper()):
            with self.subTest(bad=bad[:5]):
                self.assertEqual(self.api("GET", "/api/v1/profile", token=bad).status_code, 401)
        self.scoped_file.write_text("short\n", encoding="utf-8")       # too short to be a token: never accepted
        self.assertEqual(self.api("GET", "/api/v1/profile", token="short").status_code, 401)
        self.scoped_file.unlink()
        self.assertEqual(self.api("GET", "/api/v1/profile", token=new).status_code, 401)
        self.assertEqual(self.api("GET", "/api/v1/profile").status_code, 200)

    def test_testing_app_without_path_has_no_scoped_token(self):
        app = create_app(db_path=self.repo.db_path, testing=True, profile_path=self.profile)
        self.assertIsNone(app.config["AUTOFILL_TOKEN_FILE"])
        r = app.test_client().get("/api/v1/profile", headers={"Authorization": f"Bearer {self.scoped}"},
                                  base_url="http://127.0.0.1:5057")
        self.assertEqual(r.status_code, 401)


class RequestShapeTest(ApiBase):
    def test_nested_json_and_huge_id_are_400(self):
        pk = self.save()
        deep = "[" * 100_000 + "]" * 100_000
        for path in (f"/api/v1/packets/{pk['id']}/prefilled", f"/api/v1/packets/{pk['id']}/submitted", "/api/v1/tasks"):
            with self.subTest(path=path):
                self.assert_error(self.api("POST", path, data=deep), 400, "validation")
        huge = "99999999999999999999999"
        for method, path in (("GET", f"/api/v1/packets/{huge}/resume"), ("POST", f"/api/v1/packets/{huge}/submitted"),
                             ("GET", f"/api/v1/postings/{huge}")):
            with self.subTest(path=path):
                self.assert_error(self.api(method, path, json={}), 400, "validation")

    def test_prefilled_body_over_256_kb_is_413(self):
        pk = self.save()
        item = {"label": "Long", "category": None, "value": "v" * 2000, "source": None}
        big = {**REPORT, "filled": [item] * 140}                         # about 290 KB of JSON
        self.assertGreater(len(json.dumps(big)), 256 * 1024)
        self.assert_error(self.api("POST", f"/api/v1/packets/{pk['id']}/prefilled", json=big), 413, "too_large")
        self.assertEqual(self.repo.packet_view(pk["id"])["runs"], 0)
        ok = {**REPORT, "filled": [item] * 100}                         # about 210 KB: accepted
        self.assertEqual(self.api("POST", f"/api/v1/packets/{pk['id']}/prefilled", json=ok).status_code, 200)

    def test_generic_note_actor_and_ts_set_by_server(self):
        r = self.api("POST", "/api/v1/events", json={"kind": "note", "actor": "extension", "summary": "x",
                                                     "ts": "2020-01-01T00:00:00Z"})
        data = r.get_json()["data"]
        self.assertEqual((r.status_code, data["actor"]), (201, "claude"))
        self.assertNotEqual(data["ts"], "2020-01-01T00:00:00Z")


class WriteTokenTest(unittest.TestCase):
    """Fix round 2, R3: the temp file is created fresh (O_EXCL | O_NOFOLLOW, 0600), then os.replace'd."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = pathlib.Path(self.tmp.name)
        self.file = self.dir / ".autofill_token"
        self.tmpfile = self.dir / ".autofill_token.tmp"

    def tearDown(self):
        self.tmp.cleanup()

    def test_planted_symlink_is_not_followed(self):
        from web import security
        victim = self.dir / "victim.txt"
        victim.write_text("keep me", encoding="utf-8")
        self.tmpfile.symlink_to(victim)
        token = security.write_token(self.file)
        self.assertEqual(victim.read_text(encoding="utf-8"), "keep me")
        self.assertEqual(self.file.read_text(encoding="utf-8").strip(), token)
        self.assertFalse(self.file.is_symlink())
        self.assertEqual(stat.S_IMODE(self.file.stat().st_mode), 0o600)
        self.assertFalse(self.tmpfile.exists() or self.tmpfile.is_symlink())

    def test_leftover_loose_tmp_is_replaced(self):
        from web import security
        self.tmpfile.write_text("old", encoding="utf-8")
        self.tmpfile.chmod(0o644)
        security.write_token(self.file)
        self.assertEqual(stat.S_IMODE(self.file.stat().st_mode), 0o600)
        self.assertFalse(self.tmpfile.exists())

    def test_open_flags(self):
        from web import security
        import os
        with mock.patch.object(security.os, "open", wraps=os.open) as spy:
            security.write_token(self.file)
        flags, mode = spy.call_args.args[1], spy.call_args.args[2]
        for flag in (os.O_CREAT, os.O_EXCL, os.O_WRONLY, os.O_NOFOLLOW):
            self.assertTrue(flags & flag)
        self.assertEqual(mode, 0o600)


class AutofillTokenCliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = pathlib.Path(self.tmp.name)
        self.file = self.dir / ".autofill_token"
        self.profile = self.dir / "profile.yaml"
        self.profile.write_text("version: 1\n", encoding="utf-8")
        self.profile.chmod(0o664)

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, argv):
        import ct
        with mock.patch.object(ct, "AUTOFILL_TOKEN_FILE", self.file), mock.patch.object(ct, "PROFILE", self.profile):
            return ct.autofill_token(argv)

    def test_create_keep_rotate(self):
        out = self.run_cli([])
        token = self.file.read_text(encoding="utf-8").strip()
        self.assertGreaterEqual(len(token), 32)
        self.assertEqual(stat.S_IMODE(self.file.stat().st_mode), 0o600)
        self.assertNotIn(token, out)                                     # never printed
        self.assertEqual(stat.S_IMODE(self.profile.stat().st_mode), 0o600)   # the CLI tightens profile.yaml
        again = self.run_cli([])
        self.assertIn("--rotate", again)
        self.assertEqual(self.file.read_text(encoding="utf-8").strip(), token)
        rotated = self.run_cli(["--rotate"])
        new = self.file.read_text(encoding="utf-8").strip()
        self.assertNotEqual(new, token)
        self.assertNotIn(new, rotated)
        self.assertEqual(stat.S_IMODE(self.file.stat().st_mode), 0o600)
        with self.assertRaises(SystemExit):
            self.run_cli(["--force"])

    def test_loose_existing_file_is_tightened(self):
        self.file.write_text("x" * 43 + "\n", encoding="utf-8")
        self.file.chmod(0o644)
        self.run_cli([])
        self.assertEqual(stat.S_IMODE(self.file.stat().st_mode), 0o600)

    def test_main_dispatch_needs_no_database(self):
        import ct
        with mock.patch.object(ct, "AUTOFILL_TOKEN_FILE", self.file), mock.patch.object(ct, "PROFILE", self.profile), \
                mock.patch.object(ct, "DB", self.dir / "missing.db"):
            self.assertIn("wrote", ct.main(["autofill-token"]))


if __name__ == "__main__":
    unittest.main()
