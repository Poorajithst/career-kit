#!/usr/bin/env python3
"""Tests for the auto-submit HTTP surface (contract kit-1.4): /claim, /submitted mode, automation in the match.
Temp databases and a temp settings.yaml only.

Run from the kit root:  python3 -m unittest tests.test_auto_submit_api -v
"""
import pathlib
import sys
import unittest

import yaml

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import _root  # noqa: E402,F401  (engine/ on sys.path)
from test_autofill_api import PDF_SHA, ApiBase  # noqa: E402,F401
from test_packets import GH_URL, REPORT  # noqa: E402

import repo  # noqa: E402
from automation import Automation  # noqa: E402
from web import create_app  # noqa: E402

TS = r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$"


class AutoBase(ApiBase):
    def setUp(self):
        super().setUp()
        self.settings = self.dir / "settings.yaml"       # the path ApiBase gave create_app; read on every request
        self.set_automation({"auto_submit": True, "daily_cap": 5, "password_manager": "browser"})
        self.automation = Automation(True, 5, "browser")

    def set_automation(self, section):
        self.settings.write_text(yaml.safe_dump({"automation": section}), encoding="utf-8")

    def approved(self):
        pk = self.save()
        self.repo.approve_packet(pk["id"], automation=self.automation)
        return pk

    def claim(self, pk, body=None, **kw):
        return self.api("POST", f"/api/v1/packets/{pk['id']}/claim", json={} if body is None else body, **kw)


class ClaimTest(AutoBase):
    def test_claim_with_scoped_token(self):
        pk = self.approved()
        r = self.claim(pk, token=self.scoped)
        self.assertEqual(r.status_code, 200)
        data = r.get_json()["data"]
        self.assertEqual(list(data), ["packet_id", "claimed_at", "used_today", "daily_cap", "already_claimed"])
        self.assertRegex(data["claimed_at"], TS)
        self.assertEqual((data["packet_id"], data["used_today"], data["daily_cap"], data["already_claimed"]),
                         (pk["id"], 1, 5, False))
        again = self.claim(pk, {"url": GH_URL}, token=self.scoped).get_json()["data"]
        self.assertEqual((again["already_claimed"], again["used_today"]), (True, 1))

    def test_claim_check_order(self):
        pk = self.save()
        r = self.claim(pk, token=False)
        self.assertEqual((r.status_code, r.get_json()["error"]["code"]), (401, "unauthorized"))
        self.assert_error(self.claim({"id": 9999}), 404, "not_found")
        self.set_automation({"auto_submit": False})
        self.assert_error(self.claim(pk), 409, "auto_submit_off")
        self.set_automation({"auto_submit": True})
        self.assert_error(self.claim(pk), 409, "not_approved")

    def test_claim_bad_settings_is_off(self):
        pk = self.approved()
        self.set_automation({"auto_submit": True, "daily_cap": "five"})
        body = self.assert_error(self.claim(pk), 409, "auto_submit_off")
        self.assertIn("automation.daily_cap", body["error"]["message"])

    def test_claim_cap_body(self):
        self.set_automation({"auto_submit": True, "daily_cap": 1})
        a = self.approved()
        post = self.repo.create("postings", {"employer_id": self.emp["id"], "title": "Analyst Two",
                                             "url": GH_URL + "2"})
        b = self.save(post["id"])
        self.repo.approve_packet(b["id"], automation=Automation(True, 1, "browser"))
        self.assertEqual(self.claim(a).status_code, 200)
        body = self.assert_error(self.claim(b), 409, "daily_cap")
        self.assertEqual(body["error"]["message"], "daily cap reached: 1 of 1 used today")

    def test_claim_refused_after_hand_logged_send(self):
        """R15: the match says not eligible and /claim answers 409 packet_closed once the send is logged by hand."""
        pk = self.approved()
        self.repo.log_send(self.post["id"], self.out / "resume.pdf", actor="user")
        self.assertFalse(self.match(GH_URL).get_json()["data"]["automation"]["eligible"])
        body = self.assert_error(self.claim(pk, token=self.scoped), 409, "packet_closed")
        self.assertEqual(body["error"]["message"],
                         f"posting #{self.post['id']} is already applied; PURA will not submit it again")
        self.assertEqual(self.repo.auto_used_today(), 0)

    def test_claim_unknown_body_key(self):
        pk = self.approved()
        self.assert_error(self.claim(pk, {"x": 1}), 400, "validation")
        self.assert_error(self.claim(pk, {"url": 5}), 400, "validation")


class MatchAutomationTest(AutoBase):
    def test_match_serves_approved_with_automation(self):
        pk = self.approved()
        data = self.match(GH_URL).get_json()["data"]
        self.assertEqual(data["packet"]["status"], "approved")
        self.assertRegex(data["packet"]["approved_at"], TS)
        self.assertEqual(data["automation"], {"auto_submit": True, "daily_cap": 5, "used_today": 0, "eligible": True})
        picked = self.match(GH_URL, pk["id"]).get_json()["data"]
        self.assertEqual(picked["automation"]["eligible"], True)

    def test_match_after_claim_is_not_eligible(self):
        """R12: a packet is pressed at most once per approval, so the match stops offering it."""
        pk = self.approved()
        self.assertEqual(self.claim(pk).status_code, 200)
        data = self.match(GH_URL).get_json()["data"]
        self.assertEqual(data["automation"], {"auto_submit": True, "daily_cap": 5, "used_today": 1,
                                              "eligible": False})

    def test_match_packet_pressed_at(self):
        """R17: packet.pressed_at is the last press of this packet (null before any), kept after revoke."""
        pk = self.approved()
        self.assertIsNone(self.match(GH_URL).get_json()["data"]["packet"]["pressed_at"])
        stamp = self.claim(pk).get_json()["data"]["claimed_at"]
        self.repo.revoke_packet(pk["id"], actor="user")
        packet = self.match(GH_URL).get_json()["data"]["packet"]
        self.assertEqual(packet["pressed_at"], stamp)
        self.assertEqual(list(packet)[-2:], ["pressed_at", "resume"])

    def test_match_automation_when_off(self):
        self.approved()
        self.set_automation({"auto_submit": False})
        data = self.match(GH_URL).get_json()["data"]
        self.assertEqual(data["automation"], {"auto_submit": False, "daily_cap": 5, "used_today": 0,
                                              "eligible": False})

    def test_prefilled_keeps_approved(self):
        pk = self.approved()
        r = self.api("POST", f"/api/v1/packets/{pk['id']}/prefilled", json=REPORT, token=self.scoped)
        self.assertEqual((r.status_code, r.get_json()["data"]["status"]), (200, "approved"))


class SubmittedModeTest(AutoBase):
    def submit(self, pk, body):
        return self.api("POST", f"/api/v1/packets/{pk['id']}/submitted", json=body, token=self.scoped)

    def test_submitted_mode_auto_needs_claim(self):
        pk = self.approved()
        self.assert_error(self.submit(pk, {"mode": "auto"}), 409, "not_claimed")

    def test_submitted_mode_auto(self):
        pk = self.approved()
        self.claim(pk)
        r = self.submit(pk, {"mode": "auto", "url": GH_URL})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.repo.packet_view(pk["id"])["submit_mode"], "auto")

    def test_submitted_default_mode_is_manual(self):
        pk = self.save()
        self.assertEqual(self.submit(pk, {}).status_code, 200)
        self.assertEqual(self.repo.packet_view(pk["id"])["submit_mode"], "manual")

    def test_submitted_bad_mode(self):
        pk = self.approved()
        self.assert_error(self.submit(pk, {"mode": "robot"}), 400, "validation")
        self.assert_error(self.submit(pk, {"mode": 1}), 400, "validation")
        self.assert_error(self.submit(pk, {"other": 1}), 400, "validation")


class SettingsPathTest(AutoBase):
    def test_create_app_takes_settings_path(self):
        app = create_app(db_path=self.repo.db_path, testing=True, port=5057, profile_path=self.profile,
                         settings_path=self.settings)
        self.assertEqual(app.config["SETTINGS_PATH"], self.settings)


class NoApprovalRouteTest(AutoBase):
    def test_no_api_route_approves(self):
        rules = [r.rule for r in self.app.url_map.iter_rules() if r.rule.startswith("/api/") and "approv" in r.rule]
        self.assertEqual(rules, [])
        pk = self.save()
        r = self.api("PATCH", f"/api/v1/packets/{pk['id']}", json={"status": "approved"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.repo.packet_view(pk["id"])["status"], "ready")


if __name__ == "__main__":
    unittest.main()
