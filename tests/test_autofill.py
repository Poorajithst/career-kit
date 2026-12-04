#!/usr/bin/env python3
"""Tests for autofill.py: answers/profile validation, the match merge and the fill-report check (contract 3-5, 11).

Pure: no network, no database (except the error-mapping test, which uses a Flask request context only).
Run from career/:  python3 -m unittest tracker/test_autofill.py -v
"""
import copy
import datetime
import json
import pathlib
import sys
import tempfile
import unittest

import yaml

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import _root  # noqa: E402,F401  (engine/ on sys.path)
import paths  # noqa: E402

import autofill  # noqa: E402
import repo  # noqa: E402

# Contract section 11.1, verbatim.
PROFILE = json.loads("""
{
  "version": 1, "approved": true,
  "firstName": "Jordan", "lastName": "Example", "preferredName": "",
  "email": "jordan@example.com", "phone": "+1 555 555 0100",
  "city": "Springfield", "state": "Illinois", "zipCode": "", "country": "United States",
  "linkedin": "https://www.linkedin.com/in/jordan-example", "portfolio": "https://jordan.example.com",
  "workExperience": [{"company": "Example State University", "title": "Data Analyst",
                      "location": "Springfield, IL", "startMonth": 10, "startYear": 2025, "current": true}],
  "education": [{"school": "Example State University", "degree": "Master of Science",
                 "fieldOfStudy": "Information Technology", "gradYear": 2025},
                {"school": "Sample Technical College", "degree": "Bachelor of Technology",
                 "fieldOfStudy": "Information Technology", "gradYear": 2020}],
  "standard": {"workAuthorization": true, "sponsorshipNeeded": true, "willingToRelocate": true,
               "workArrangement": ["Hybrid", "On-site"], "visaType": "OPT"},
  "custom": []
}
""")

# Contract section 11.2, verbatim (the Example Co / Analyst, Data persona row).
MATCH_200 = json.loads("""
{
  "packet": {
    "id": 12, "posting_id": 36, "status": "ready", "ats": "greenhouse", "generic": false,
    "employer": "Example Co", "title": "Analyst, Data",
    "apply_url": "https://job-boards.greenhouse.io/example-research/jobs/1234500001",
    "match_key": "greenhouse/1234500001", "account_email": null,
    "prepared_at": "2026-11-29T21:04:05Z", "prefilled_at": null, "approved_at": null, "pressed_at": null,
    "resume": {"filename": "resume.pdf",
               "sha256": "3e1c5e8b0d8a2b0c1b9b6c2a1f1d7f0f6b8e2c5d4a3b2c1d0e9f8a7b6c5d4e3f",
               "size": 13, "url": "/api/v1/packets/12/resume"}
  },
  "profile": {
    "firstName": "Jordan", "lastName": "Example", "preferredName": "",
    "email": "jordan@example.com", "phone": "+1 555 555 0100",
    "city": "Springfield", "state": "Illinois", "zipCode": "", "country": "United States",
    "linkedin": "https://www.linkedin.com/in/jordan-example", "portfolio": "https://jordan.example.com",
    "workExperience": [{"company": "Example State University", "title": "Data Analyst",
                        "location": "Springfield, IL", "startMonth": 10, "startYear": 2025, "current": true}],
    "education": [{"school": "Example State University", "degree": "Master of Science",
                   "fieldOfStudy": "Information Technology", "gradYear": 2025}]
  },
  "answers": {
    "standard": {"workAuthorization": true, "sponsorshipNeeded": true, "willingToRelocate": true,
                 "workArrangement": ["Hybrid", "On-site"], "visaType": "OPT", "salaryMin": "98000"},
    "custom": [{"match": "are you open to working in-person", "answer": "Yes"}]
  }
}
""")

# Contract section 3.4 request body, verbatim.
REPORT = json.loads("""
{
  "url": "https://job-boards.greenhouse.io/example-research/jobs/1234500001",
  "filled": [
    {"label": "First Name", "category": "firstName", "value": "Jordan", "source": "static-map"},
    {"label": "Resume/CV", "category": "resume", "value": "Jordan_Example_Resume_Data_Analyst.pdf", "source": "static-map"}
  ],
  "unmatched": [
    {"label": "Why Example Co?", "category": null, "reason": "no-value"},
    {"label": "Gender", "category": "gender", "reason": "no-value"}
  ]
}
""")


def packet_row(ats="greenhouse", answers=None):
    """A joined packet row as T6 builds it: the packets columns plus employer, title and a resume sub-dict."""
    return {"id": 12, "posting_id": 36, "status": "ready", "ats": ats, "employer": "Example Co",
            "title": "Analyst, Data", "apply_url": "https://job-boards.greenhouse.io/example-research/jobs/1234500001",
            "match_key": "greenhouse/1234500001", "account_email": None, "prepared_at": "2026-11-29T21:04:05Z",
            "prefilled_at": None, "resume_file": "out/resume.pdf", "resume_sha256": "f" * 64, "notes": "x",
            "answers_json": json.dumps(answers or {"standard": {}, "custom": []}),
            "resume": {"filename": "resume.pdf", "sha256": "f" * 64, "size": 13}}


YEAR = datetime.date.today().year  # the rolling earliestStartYear range starts this year


class AnswersTest(unittest.TestCase):
    def test_validate_answers_accepts_contract_fixture(self):
        answers = MATCH_200["answers"]
        out = autofill.validate_answers(answers)
        self.assertEqual(out, answers)
        self.assertIsNot(out, answers)

    def test_validate_answers_normalizes_match(self):
        out = autofill.validate_answers({"standard": {}, "custom": [{"match": "  Are   You\tOPEN ", "answer": "Yes"}]})
        self.assertEqual(out["custom"], [{"match": "are you open", "answer": "Yes"}])

    def test_validate_answers_accepts_every_standard_key(self):
        standard = {"workAuthorization": True, "sponsorshipNeeded": True, "willingToRelocate": False,
                    "needsRelocationAssistance": False, "willingToTravel": True, "workArrangement": ["Remote"],
                    "salaryMin": "98000", "salaryMax": "180000", "earliestStartMonth": 1, "earliestStartYear": YEAR,
                    "noticePeriod": "2 weeks", "visaType": "H-1B", "securityClearance": "None"}
        self.assertEqual(set(standard), set(autofill.STANDARD_KEYS))
        self.assertEqual(autofill.validate_answers({"standard": standard, "custom": []})["standard"], standard)

    def test_validate_answers_rejects(self):
        ok = {"standard": {}, "custom": []}
        cases = {
            "unknown key": ({**ok, "standard": {"hearAbout": "LinkedIn"}}, "hearAbout"),
            "bool": ({**ok, "standard": {"workAuthorization": "yes"}}, "workAuthorization"),
            "label": ({**ok, "standard": {"visaType": "STEM OPT"}}, "visaType"),
            "salary": ({**ok, "standard": {"salaryMin": "$150k"}}, "salaryMin"),
            "month": ({**ok, "standard": {"earliestStartMonth": 13, "earliestStartYear": YEAR}}, "earliestStartMonth"),
            "month without year": ({**ok, "standard": {"earliestStartMonth": 3}}, "earliestStartYear"),
            "year bool": ({**ok, "standard": {"earliestStartYear": True}}, "earliestStartYear"),
            "arrangement": ({**ok, "standard": {"workArrangement": ["Office"]}}, "workArrangement"),
            "short match": ({**ok, "custom": [{"match": "ab", "answer": "x"}]}, "match"),
            "too many": ({**ok, "custom": [{"match": f"question {i}", "answer": "x"} for i in range(51)]}, "custom"),
            "eeo custom": ({**ok, "custom": [{"match": "what is your gender", "answer": "x"}]},
                           "EEO answers are never stored"),
            "eeo standard": ({**ok, "standard": {"gender": "x"}}, "EEO answers are never stored"),
            "top-level key": ({**ok, "extra": 1}, "extra"),
            "missing custom": ({"standard": {}}, "custom"),
            "not an object": ([], "object"),
            "empty answer": ({**ok, "custom": [{"match": "why us", "answer": ""}]}, "answer"),
            "extra entry key": ({**ok, "custom": [{"match": "why us", "answer": "x", "note": 1}]}, "note"),
        }
        for name, (obj, msg) in cases.items():
            with self.subTest(name):
                with self.assertRaisesRegex(repo.ValidationError, msg):
                    autofill.validate_answers(obj)


class ProfileTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = pathlib.Path(self.tmp.name) / "profile.yaml"

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, obj):
        self.path.write_text(yaml.safe_dump(obj, sort_keys=False), encoding="utf-8")

    def assert_code(self, code, needle=""):
        with self.assertRaises(autofill.ProfileError) as cm:
            autofill.load_profile(self.path)
        self.assertEqual(cm.exception.code, code)
        self.assertIn(needle, str(cm.exception))
        self.assertIsInstance(cm.exception, repo.ConflictError)

    def test_load_profile_states(self):
        self.assert_code("profile_invalid")                            # missing file
        self.write({**PROFILE, "approved": False})
        self.assert_code("profile_not_approved")
        self.write(PROFILE)
        self.assertEqual(autofill.load_profile(self.path), PROFILE)
        self.write({**PROFILE, "race": 0})
        self.assert_code("profile_invalid", "race")
        self.write({**PROFILE, "linkedin": "linkedin.com/in/x"})
        self.assert_code("profile_invalid", "linkedin")

    def test_load_profile_invalid_cases(self):
        no_approved = {k: v for k, v in PROFILE.items() if k != "approved"}
        cases = {
            "missing required": ({k: v for k, v in PROFILE.items() if k != "email"}, "email"),
            "bad email": ({**PROFILE, "email": "nope"}, "email"),
            "long phone": ({**PROFILE, "phone": "1" * 21}, "phone"),
            "version": ({**PROFILE, "version": 2}, "version"),
            "http url": ({**PROFILE, "portfolio": "http://jordan.example.com"}, "portfolio"),
            "bad standard": ({**PROFILE, "standard": {"hearAbout": "x"}}, "hearAbout"),
            "bad custom": ({**PROFILE, "custom": [{"match": "your pronouns", "answer": "x"}]}, "EEO"),
            "work key": ({**PROFILE, "workExperience": [{**PROFILE["workExperience"][0], "salary": 1}]}, "salary"),
            "work type": ({**PROFILE, "workExperience": [{**PROFILE["workExperience"][0], "current": "yes"}]},
                          "current"),
            "edu missing": ({**PROFILE, "education": [{"school": "X"}]}, "degree"),
            "approved not bool": ({**PROFILE, "approved": "yes"}, "approved"),
        }
        for name, (obj, needle) in cases.items():
            with self.subTest(name):
                self.write(obj)
                self.assert_code("profile_invalid", needle)
        self.write(no_approved)
        self.assert_code("profile_not_approved")

    def test_unparsable_and_non_mapping(self):
        self.path.write_text("a: [unclosed", encoding="utf-8")
        self.assert_code("profile_invalid")
        self.path.write_text("- just a list\n", encoding="utf-8")
        self.assert_code("profile_invalid")

    def test_work_description_optional_and_bounded(self):
        """Workday requires a Role Description per job (30 Nov 2026): an optional multi-line text, at most 2000
        characters (the extension's own limit), never required and never a non-string."""
        job = {**PROFILE["workExperience"][0], "description": "Line one.\nLine two."}
        self.write({**PROFILE, "workExperience": [job]})
        self.assertEqual(autofill.load_profile(self.path)["workExperience"][0]["description"], "Line one.\nLine two.")
        self.write({**PROFILE, "workExperience": [{**job, "description": "x" * 2001}]})
        self.assert_code("profile_invalid", "description")
        self.write({**PROFILE, "workExperience": [{**job, "description": 5}]})
        self.assert_code("profile_invalid", "description")

    def test_phone_device_type_and_languages(self):
        """The profile carries a phone device type and a list of languages with proficiency levels."""
        langs = [{"language": "English", "proficiency": "Fluent"}, {"language": "Spanish", "proficiency": "Native"}]
        self.write({**PROFILE, "phoneDeviceType": "Mobile", "languages": langs})
        loaded = autofill.load_profile(self.path)
        self.assertEqual((loaded["phoneDeviceType"], loaded["languages"]), ("Mobile", langs))
        cases = {
            "device label": ({**PROFILE, "phoneDeviceType": "Pager"}, "phoneDeviceType"),
            "languages not list": ({**PROFILE, "languages": "English"}, "languages"),
            "proficiency label": ({**PROFILE, "languages": [{"language": "English", "proficiency": "Great"}]},
                                  "proficiency"),
            "language key": ({**PROFILE, "languages": [{**langs[0], "dialect": "US"}]}, "dialect"),
            "language missing": ({**PROFILE, "languages": [{"proficiency": "Fluent"}]}, "language"),
        }
        for name, (obj, needle) in cases.items():
            with self.subTest(name):
                self.write(obj)
                self.assert_code("profile_invalid", needle)

    def test_reads_file_every_call(self):
        self.write({**PROFILE, "approved": False})
        self.assert_code("profile_not_approved")
        self.write(PROFILE)
        self.assertTrue(autofill.load_profile(self.path)["approved"])

    def test_real_profile_draft_is_valid(self):
        """The persona's profile.yaml: valid once approved (approved itself is a bool), no EEO or per-packet keys."""
        real = paths.profile()
        self.assertTrue(real.is_file(), "profile.yaml is missing")
        data = yaml.safe_load(real.read_text(encoding="utf-8"))
        self.assertIsInstance(data["approved"], bool)                  # stays green once the user approves it
        if data["approved"]:
            autofill.load_profile(real)
        else:
            with self.assertRaises(autofill.ProfileError) as cm:
                autofill.load_profile(real)
            self.assertEqual(cm.exception.code, "profile_not_approved")
        self.write({**data, "approved": True})
        loaded = autofill.load_profile(self.path)
        self.assertEqual((loaded["firstName"], loaded["lastName"]), ("Jordan", "Example"))
        self.assertFalse(set(data) & autofill.EEO_KEYS)
        standard = data.get("standard") or {}
        for key in ("salaryMin", "salaryMax", "earliestStartMonth", "earliestStartYear", "noticePeriod"):
            self.assertNotIn(key, standard)
            self.assertNotIn(key, data)
        self.assertEqual(standard.get("willingToRelocate"), True)
        self.assertEqual(standard.get("workArrangement"), ["Remote", "Hybrid"])
        self.assertNotIn(",", loaded["firstName"] + loaded["lastName"])   # no credential suffix in the name fields


class EeoTextTest(unittest.TestCase):
    """Fix round 1, item 3: EEO terms are found after the extension's normalization, and in the space-stripped form."""

    def test_custom_match_bypasses_rejected(self):
        for text in ("gen-der", "g.e.n.d.e.r", "racial identity", "what is your sex", "lgbtq+ community member",
                     "sexual-orientation", "sexualorientation", "Sexual Orientation?", "your ethnicity",
                     "latinx heritage", "gender identity", "disability status", "vet-eran", "pro noun s"):
            with self.subTest(text=text):
                self.assertTrue(autofill.is_eeo_text(text))
                with self.assertRaisesRegex(repo.ValidationError, "EEO"):
                    autofill.validate_custom([{"match": text, "answer": "x"}])

    def test_unicode_folds_before_checks(self):
        """Fix round 2, R1: NFKC first; a match that the extension normalizes to under 3 characters is refused."""
        with self.assertRaisesRegex(repo.ValidationError, "EEO"):
            autofill.validate_custom([{"match": "ｇｅｎｄｅｒ", "answer": "x"}])          # fullwidth -> "gender"
        for text in ("性別を教えてください", "あなたの性別", "!!!", "a-b", "¿¡?"):
            with self.subTest(text=text):
                with self.assertRaisesRegex(repo.ValidationError, "3-200 characters"):
                    autofill.validate_custom([{"match": text, "answer": "x"}])
        self.assertEqual(autofill.validate_custom([{"match": "Ｗｈｙ  Example Co", "answer": "x"}])[0]["match"],
                         "why example co")                                          # stored in NFKC form

    def test_ordinary_questions_pass(self):
        for text in ("why example co", "are you open to working in-person", "years of experience with Jira",
                     "do you live in Essex or Sussex", "what is your notice period"):
            with self.subTest(text=text):
                self.assertFalse(autofill.is_eeo_text(text))
                autofill.validate_custom([{"match": text, "answer": "x"}])

    def test_allowed_keys_are_not_eeo_and_eeo_keys_are(self):
        for key in [*autofill.STANDARD_KEYS, *autofill.PROFILE_KEYS, *autofill.WORK_FIELDS, *autofill.EDUCATION_FIELDS]:
            self.assertFalse(autofill._is_eeo_key(key), key)
        for key in autofill.EEO_KEYS - {"dateOfBirth", "skipEeo", "smsConsent", "communities"}:
            self.assertTrue(autofill._is_eeo_key(key), key)
        with self.assertRaisesRegex(repo.ValidationError, "EEO"):
            autofill.validate_standard({"sexOrientation": "x"})


class MergeTest(unittest.TestCase):
    def test_merge_packet_wins_and_custom_order(self):
        profile = {**PROFILE, "standard": {"workAuthorization": True, "salaryMin": "1"},
                   "custom": [{"match": "why this team", "answer": "profile"}]}
        pkt = packet_row(answers={"standard": {"salaryMin": "98000"},
                                  "custom": [{"match": "why this team", "answer": "packet"}]})
        out = autofill.merge_for_match(profile, pkt)
        self.assertEqual(out["answers"]["standard"], {"workAuthorization": True, "salaryMin": "98000"})
        self.assertEqual([c["answer"] for c in out["answers"]["custom"]], ["packet", "profile"])
        for key in ("approved", "version", "standard", "custom"):
            self.assertNotIn(key, out["profile"])
        self.assertIs(out["packet"]["generic"], False)
        self.assertIs(autofill.merge_for_match(profile, packet_row(ats="google"))["packet"]["generic"], True)
        self.assertEqual(profile["standard"], {"workAuthorization": True, "salaryMin": "1"})   # inputs untouched

    def test_merge_matches_contract_fixture_shape(self):
        profile = copy.deepcopy(PROFILE)
        profile["education"] = profile["education"][:1]
        pkt = packet_row(answers={"standard": {"salaryMin": "98000"},
                                  "custom": [{"match": "are you open to working in-person", "answer": "Yes"}]})
        pkt["resume"] = {"filename": "resume.pdf", "sha256": MATCH_200["packet"]["resume"]["sha256"], "size": 13}
        want = {k: v for k, v in MATCH_200.items() if k != "automation"}      # the handler adds `automation`
        self.assertEqual(autofill.merge_for_match(profile, pkt), want)


class ReportTest(unittest.TestCase):
    def test_validate_report(self):
        out = autofill.validate_report(REPORT)
        self.assertEqual(out, REPORT)
        self.assertIsNot(out, REPORT)
        self.assertEqual(autofill.validate_report({"url": "http://x.test/a", "filled": [], "unmatched": []})["filled"],
                         [])

    def test_eeo_values_never_kept(self):
        """Fix round 1, item 7: a filled EEO field keeps its label and category; its value is dropped."""
        body = {**REPORT, "filled": REPORT["filled"] + [
            {"label": "Gender", "category": "gender", "value": "Male", "source": "options"},
            {"label": "Race / Ethnicity", "category": None, "value": "Asian", "source": "ml"},
            {"label": "Veteran status", "category": "veteranStatus", "value": "No", "source": "options"}]}
        out = autofill.validate_report(body)
        n = len(REPORT["filled"])
        self.assertEqual(out["filled"][:n], REPORT["filled"])                    # ordinary fields kept as sent
        for item in out["filled"][n:]:
            self.assertIsNone(item["value"], item)
        self.assertEqual([i["label"] for i in out["filled"][n:]], ["Gender", "Race / Ethnicity", "Veteran status"])
        self.assertEqual(out["filled"][n]["category"], "gender")
        self.assertEqual(body["filled"][n]["value"], "Male")                     # input untouched

    def test_validate_report_rejects(self):
        item = REPORT["filled"][0]
        miss = REPORT["unmatched"][0]
        cases = {
            "missing url": {k: v for k, v in REPORT.items() if k != "url"},
            "ftp url": {**REPORT, "url": "ftp://x/y"},
            "long url": {**REPORT, "url": "https://x.test/" + "a" * 2040},
            "501 filled": {**REPORT, "filled": [item] * 501},
            "guessed": {**REPORT, "unmatched": [{**miss, "reason": "guessed"}]},
            "long label": {**REPORT, "filled": [{**item, "label": "x" * 301}]},
            "empty label": {**REPORT, "filled": [{**item, "label": ""}]},
            "long value": {**REPORT, "filled": [{**item, "value": "x" * 2001}]},
            "bad source": {**REPORT, "filled": [{**item, "source": "llm"}]},
            "long category": {**REPORT, "filled": [{**item, "category": "c" * 61}]},
            "missing key": {**REPORT, "filled": [{k: v for k, v in item.items() if k != "source"}]},
            "extra key": {**REPORT, "filled": [{**item, "bytes": "x"}]},
            "list not list": {**REPORT, "unmatched": {}},
            "not object": [],
        }
        for name, body in cases.items():
            with self.subTest(name):
                with self.assertRaises(repo.ValidationError):
                    autofill.validate_report(body)


class ErrorCodeTest(unittest.TestCase):
    def test_repo_error_code_and_api_mapping(self):
        self.assertIsNone(repo.ValidationError("x").code)
        self.assertEqual(repo.ConflictError("x", code="ambiguous_match").code, "ambiguous_match")
        from web import create_app, errors, security
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(db_path=pathlib.Path(tmp) / "unused.db", testing=True, port=5057)
        with app.test_request_context("/api/v1/profile"):
            resp = errors.repo_error(autofill.ProfileError("approve it first", "profile_not_approved"))
            self.assertEqual(resp.status_code, 409)
            self.assertEqual(resp.get_json()["error"], {"code": "profile_not_approved", "message": "approve it first"})
            resp = errors.repo_error(repo.ConflictError("dup"))
            self.assertEqual(resp.get_json()["error"]["code"], "conflict")
            resp = security.api_error(409, "ambiguous_match", "2 packets", data={"candidates": []})
            self.assertEqual(resp.get_json(), {"ok": False, "data": {"candidates": []},
                                               "error": {"code": "ambiguous_match", "message": "2 packets"}})


if __name__ == "__main__":
    unittest.main()
