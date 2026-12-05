"""Autofill data rules: packet answers, profile.yaml, the match merge and the fill report (autofill-contract.md 3-5).

Pure functions: no network, no database. The packet methods (Repo) and the API endpoints call these, so the CLI and
the HTTP side apply one set of rules. Every validator returns a new object and never mutates its input.

  validate_answers(obj)          -> normalized {"standard": {...}, "custom": [...]}    (contract 5)
  load_profile(path)             -> the profile.yaml dict, or ProfileError             (contract 4)
  merge_for_match(profile, pkt)  -> the GET /packets/match 200 `data` object            (contract 3.2)
  validate_report(body)          -> the POST /packets/<id>/prefilled body, validated   (contract 3.4)
"""
from __future__ import annotations

import copy
import datetime as dt
import json
import pathlib
import re
import unicodedata
import urllib.parse

import yaml

import repo

ValidationError = repo.ValidationError

WORK_ARRANGEMENTS = ("Remote", "Hybrid", "On-site")
NOTICE_PERIODS = ("Immediately", "2 weeks", "1 month", "2 months", "3+ months")
# Workday "Phone Device Type" and language "Level" (30 Nov 2026). The extension fills the device type only when it is
# Mobile (its own fixed value).
PHONE_DEVICE_TYPES = ("Mobile", "Landline")
PROFICIENCIES = ("Native", "Fluent", "Advanced", "Intermediate", "Basic")
VISA_TYPES = ("US Citizen", "Green Card / Permanent Resident", "H-1B", "L-1", "O-1", "TN", "E-2", "OPT", "CPT", "F-1",
              "Other")
CLEARANCES = ("None", "Confidential", "Secret", "Top Secret", "TS/SCI")

def start_year_range(today: dt.date) -> tuple[int, int]:
    """Contract 5.1 earliestStartYear: this year to this year + 4 (rolls with the calendar)."""
    return today.year, today.year + 4


# Contract 5.1: key -> (type, allowed). Types: bool, digits (string of digits), int (allowed = (lo, hi)),
# label (allowed = labels), labels (list, subset of allowed). "rolling-year": an int in start_year_range(today).
STANDARD_KEYS = {
    "workAuthorization": ("bool", None),
    "sponsorshipNeeded": ("bool", None),
    "willingToRelocate": ("bool", None),
    "needsRelocationAssistance": ("bool", None),
    "willingToTravel": ("bool", None),
    "workArrangement": ("labels", WORK_ARRANGEMENTS),
    "salaryMin": ("digits", None),
    "salaryMax": ("digits", None),
    "earliestStartMonth": ("int", (1, 12)),
    "earliestStartYear": ("rolling-year", None),
    "noticePeriod": ("label", NOTICE_PERIODS),
    "visaType": ("label", VISA_TYPES),
    "securityClearance": ("label", CLEARANCES),
}

# Contract 4: key -> (type, required). Unknown keys are refused, so EEO keys cannot creep in.
PROFILE_KEYS = {
    "version": ("version", True),
    "approved": ("approved", True),
    "firstName": ("text", True),
    "lastName": ("text", True),
    "preferredName": ("text", False),
    "email": ("email", True),
    "phone": ("phone", True),
    "city": ("text", True),
    "state": ("text", False),
    "zipCode": ("text", False),
    "country": ("text", True),
    "linkedin": ("url", False),
    "portfolio": ("url", False),
    "github": ("url", False),     # added 29 Nov 2026 for the tracker's Links panel; the extension may ignore it
    "medium": ("url", False),     # same
    "scholar": ("url", False),    # same
    "orcid": ("url", False),      # same
    "licenseLookup": ("url", False),  # same
    "phoneDeviceType": ("phoneDeviceType", False),
    "workExperience": ("work", False),
    "education": ("education", False),
    "languages": ("languages", False),
    "standard": ("standard", False),
    "custom": ("custom", False),
}
WORK_FIELDS = {"company": ("text", True), "title": ("text", True), "location": ("text", True),
               "startMonth": ("month", True), "startYear": ("year", True), "current": ("bool", True),
               "endMonth": ("month", False), "endYear": ("year", False),
               "description": ("longtext", False)}  # Workday "Role Description" (30 Nov 2026)
MAX_DESCRIPTION = 2000  # the extension's workEntrySchema limit
LANGUAGE_FIELDS = {"language": ("text", True), "proficiency": ("proficiency", True)}
EDUCATION_FIELDS = {"school": ("text", True), "degree": ("text", True), "fieldOfStudy": ("text", True),
                    "gradYear": ("year", True), "gradMonth": ("month", False)}

# Contract 5.2 words, extended in fix round 1 (security M2). Matched as substrings of the normalized text and of its
# space-stripped form; EEO_WORD_STARTS only at the start of a word ("sex", not "Essex").
EEO_WORDS = ("gender", "race", "racial", "ethnic", "ethnicity", "hispanic", "latino", "latinx", "veteran", "disab",
             "disability", "sexual orientation", "orientation", "transgender", "gender identity", "pronoun", "lgbt")
EEO_WORD_STARTS = ("sex",)
# Contract 4 "never present" keys (EEO, birth date, consent flags).
EEO_KEYS = frozenset({"gender", "transgender", "sexualOrientation", "race", "veteranStatus", "disabilityStatus", "lgbtq",
                      "communities", "isHispanic", "pronouns", "dateOfBirth", "skipEeo", "smsConsent"})
EEO_MESSAGE = "EEO answers are never stored"
GENERIC_ATS = frozenset({"eightfold", "google", "amazon", "other"})

FILL_SOURCES = ("static-map", "options", "heuristic", "ml", "answer-bank", "rescan")
UNMATCHED_REASONS = ("no-value", "no-option-match", "no-dropdown", "select-failed", "element-error", "wrong-type",
                     "file-on-text", "hidden")   # hidden: contract v1.2
MAX_URL = 2048
MAX_REPORT_ITEMS = 500
MAX_CUSTOM = 50
MAX_TEXT_FIELD = 200
IDENTITY_EXCLUDED = ("version", "approved", "standard", "custom")

_DIGITS = re.compile(r"^[0-9]{1,9}$")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class ProfileError(repo.ConflictError):
    """profile.yaml cannot be served. `.code` is "profile_not_approved" or "profile_invalid" (HTTP 409)."""

    CODES = ("profile_not_approved", "profile_invalid")

    def __init__(self, message: str, code: str):
        if code not in self.CODES:
            raise ValueError(f"unknown profile error code '{code}'")
        super().__init__(message, code=code)


# ---- small checks ------------------------------------------------------------------------------------------------
def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _text(where, value, *, required=False, limit=MAX_TEXT_FIELD) -> str:
    if not isinstance(value, str):
        raise ValidationError(f"{where}: expected text")
    if required and not value.strip():
        raise ValidationError(f"{where}: cannot be empty")
    if len(value) > limit:
        raise ValidationError(f"{where}: longer than {limit} characters")
    return value


def _eeo_normalize(text: str) -> str:
    """The extension's normalization (contract 5.2) after NFKC: lower case, punctuation and hyphens removed, spaces
    collapsed."""
    return " ".join(re.sub(r"[^a-z0-9\s]", "", unicodedata.normalize("NFKC", str(text)).lower()).split())


def is_eeo_text(text) -> bool:
    """True when `text` names an EEO topic, after normalization or with every space removed ("gen-der", "g e n d e r",
    "sexual-orientation", "lgbtq+" all count)."""
    norm = _eeo_normalize(text)
    flat = norm.replace(" ", "")
    if any(w in norm or w.replace(" ", "") in flat for w in EEO_WORDS):
        return True
    return any(re.search(rf"\b{w}", norm) for w in EEO_WORD_STARTS)


def _is_eeo_key(key: str) -> bool:
    """An EEO object key: a contract 4 "never present" key, or a camelCase name made of EEO words."""
    return key in EEO_KEYS or is_eeo_text(re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", str(key)))


def normalize_match(text: str) -> str:
    """Lower case, whitespace collapsed: how a custom `match` is stored (contract 5.2)."""
    return " ".join(str(text).lower().split())


def check_http_url(value, where="url", *, https_only=False) -> str:
    """An absolute http(s) URL of at most 2048 characters (https only when asked). Returns it unchanged."""
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{where}: required, an http(s) URL")
    if len(value) > MAX_URL:
        raise ValidationError(f"{where}: longer than {MAX_URL} characters")
    try:
        parts = urllib.parse.urlsplit(value.strip())
    except ValueError:
        raise ValidationError(f"{where}: not a valid URL") from None
    allowed = ("https",) if https_only else ("http", "https")
    if parts.scheme not in allowed or not parts.netloc:
        raise ValidationError(f"{where}: must be an absolute {' or '.join(s + '://' for s in allowed)} URL")
    return value


# ---- answers (contract 5) ----------------------------------------------------------------------------------------
def _standard_value(key, value):
    kind, allowed = STANDARD_KEYS[key]
    where = f"standard.{key}"
    if kind == "bool" and not isinstance(value, bool):
        raise ValidationError(f"{where}: expected true or false")
    if kind == "digits" and not (isinstance(value, str) and _DIGITS.match(value)):
        raise ValidationError(f"{where}: expected a string of digits (USD per year), e.g. \"98000\"")
    if kind == "rolling-year":
        allowed = start_year_range(dt.date.today())
        kind = "int"
    if kind == "int" and not (_is_int(value) and allowed[0] <= value <= allowed[1]):
        raise ValidationError(f"{where}: expected a whole number from {allowed[0]} to {allowed[1]}")
    if kind == "label" and value not in allowed:
        raise ValidationError(f"{where}: must be one of: {', '.join(allowed)}")
    if kind == "labels":
        if not isinstance(value, list) or any(v not in allowed for v in value) or len(set(value)) != len(value):
            raise ValidationError(f"{where}: expected a list drawn from: {', '.join(allowed)}")
        return list(value)
    return value


def validate_standard(obj) -> dict:
    """Contract 5.1 allow-list. Returns a new dict."""
    if not isinstance(obj, dict):
        raise ValidationError("standard: expected an object")
    out = {}
    for key, value in obj.items():
        if _is_eeo_key(key):
            raise ValidationError(f"standard.{key}: {EEO_MESSAGE}")
        if key not in STANDARD_KEYS:
            raise ValidationError(f"standard: unknown key '{key}'. Keys: {', '.join(STANDARD_KEYS)}")
        out[key] = _standard_value(key, value)
    if "earliestStartMonth" in out and "earliestStartYear" not in out:
        raise ValidationError("standard.earliestStartMonth needs standard.earliestStartYear")
    return out


def _custom_entry(i, entry) -> dict:
    where = f"custom[{i}]"
    if not isinstance(entry, dict):
        raise ValidationError(f"{where}: expected an object with 'match' and 'answer'")
    extra = sorted(set(entry) - {"match", "answer"})
    if extra:
        raise ValidationError(f"{where}: unknown key '{extra[0]}'; only 'match' and 'answer'")
    # NFKC first (fullwidth "ｇｅｎｄｅｒ" -> "gender"), and at least 3 characters left after the extension's own
    # normalization: a match it reduces to "" would hit every free-text field, EEO ones included.
    match = normalize_match(unicodedata.normalize("NFKC", _text(f"{where}.match", entry.get("match"))))
    if not 3 <= len(match) <= 200 or len(_eeo_normalize(match)) < 3:
        raise ValidationError(f"{where}.match: must be 3-200 characters, at least 3 of them letters or digits")
    if is_eeo_text(match):
        raise ValidationError(f"{where}.match: {EEO_MESSAGE}")
    answer = _text(f"{where}.answer", entry.get("answer"), required=True, limit=2000)
    return {"match": match, "answer": answer}


def validate_custom(obj) -> list[dict]:
    """Contract 5.2: at most 50 {match, answer} entries. Returns new entries with `match` normalized."""
    if not isinstance(obj, list):
        raise ValidationError("custom: expected a list")
    if len(obj) > MAX_CUSTOM:
        raise ValidationError(f"custom: at most {MAX_CUSTOM} entries")
    return [_custom_entry(i, e) for i, e in enumerate(obj)]


def validate_answers(obj) -> dict:
    """A packet's answers_json (contract 5): both keys required, may be empty. Returns a normalized new dict."""
    if not isinstance(obj, dict):
        raise ValidationError("answers: expected an object with 'standard' and 'custom'")
    extra = sorted(set(obj) - {"standard", "custom"})
    if extra:
        raise ValidationError(f"answers: unknown key '{extra[0]}'; only 'standard' and 'custom'")
    for key in ("standard", "custom"):
        if key not in obj:
            raise ValidationError(f"answers: '{key}' is required (it may be empty)")
    return {"standard": validate_standard(obj["standard"]), "custom": validate_custom(obj["custom"])}


# ---- profile (contract 4) ----------------------------------------------------------------------------------------
def _field(where, kind, value):
    """One typed value: text, month, year or bool."""
    if kind == "text":
        _text(where, value, required=True)
    elif kind == "longtext":
        _text(where, value, limit=MAX_DESCRIPTION)
    elif kind == "proficiency" and value not in PROFICIENCIES:
        raise ValidationError(f"{where}: must be one of: {', '.join(PROFICIENCIES)}")
    elif kind == "month" and not (_is_int(value) and 1 <= value <= 12):
        raise ValidationError(f"{where}: expected a month 1-12")
    elif kind == "year" and not (_is_int(value) and 1950 <= value <= 2100):
        raise ValidationError(f"{where}: expected a four-digit year")
    elif kind == "bool" and not isinstance(value, bool):
        raise ValidationError(f"{where}: expected true or false")


def _records(key, value, spec):
    """workExperience / education: a list of objects with the fields in `spec` (field -> (kind, required))."""
    if not isinstance(value, list):
        raise ValidationError(f"{key}: expected a list")
    for i, rec in enumerate(value):
        where = f"{key}[{i}]"
        if not isinstance(rec, dict):
            raise ValidationError(f"{where}: expected an object")
        extra = sorted(set(rec) - set(spec))
        if extra:
            raise ValidationError(f"{where}: unknown key '{extra[0]}'. Keys: {', '.join(spec)}")
        for name, (kind, required) in spec.items():
            if name in rec:
                _field(f"{where}.{name}", kind, rec[name])
            elif required:
                raise ValidationError(f"{where}: '{name}' is required")


def _profile_value(key, kind, value, required):
    if kind == "version" and not (_is_int(value) and value == 1):
        raise ValidationError("version: must be 1")
    if kind == "approved" and not isinstance(value, bool):
        raise ValidationError("approved: must be true or false")
    if kind == "text":
        _text(key, value, required=required)
    if kind == "email" and not (isinstance(value, str) and len(value) <= 254 and _EMAIL.match(value)):
        raise ValidationError("email: expected an email address")
    if kind == "phone":
        _text(key, value, required=True, limit=20)
    if kind == "url" and value != "":
        check_http_url(value, key, https_only=True)
    if kind == "work":
        _records(key, value, WORK_FIELDS)
    if kind == "education":
        _records(key, value, EDUCATION_FIELDS)
    if kind == "languages":
        _records(key, value, LANGUAGE_FIELDS)
    if kind == "phoneDeviceType" and value not in PHONE_DEVICE_TYPES:
        raise ValidationError(f"phoneDeviceType: must be one of: {', '.join(PHONE_DEVICE_TYPES)}")
    if kind == "standard":
        validate_standard(value)
    if kind == "custom":
        validate_custom(value)


def validate_profile(data) -> None:
    """Contract 4 shape check (approval is checked separately). Raises ValidationError naming the key."""
    if not isinstance(data, dict):
        raise ValidationError("expected a mapping of key: value")
    for key in data:
        if key not in PROFILE_KEYS:
            why = " (EEO and consent fields are never stored)" if _is_eeo_key(key) else ""
            raise ValidationError(f"unknown key '{key}'{why}")
    for key, (kind, required) in PROFILE_KEYS.items():
        if key in data:
            _profile_value(key, kind, data[key], required)
        elif required and key != "approved":        # a missing `approved` means "not approved" (contract 1)
            raise ValidationError(f"'{key}' is required")


def load_profile(path) -> dict:
    """Read and check profile.yaml on every call (no cache). Returns the parsed dict unchanged.

    Raises ProfileError: profile_invalid (missing, unparsable, fails contract 4), else profile_not_approved
    (`approved` is not true).
    """
    path = pathlib.Path(path)
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise ProfileError(f"{path.name} is missing; Claude drafts it in content/", "profile_invalid") from None
    except (OSError, UnicodeDecodeError) as e:
        raise ProfileError(f"{path.name} cannot be read ({type(e).__name__})", "profile_invalid") from None
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as e:
        mark = getattr(e, "problem_mark", None)
        where = f" at line {mark.line + 1}" if mark else ""
        raise ProfileError(f"{path.name} is not valid YAML{where}", "profile_invalid") from None
    try:
        validate_profile(data)
    except ValidationError as e:
        raise ProfileError(f"{path.name}: {e}", "profile_invalid") from None
    if data.get("approved") is not True:
        raise ProfileError(f"{path.name} is not approved yet; check it, then set approved: true",
                           "profile_not_approved")
    return data


# ---- match merge (contract 3.2) ----------------------------------------------------------------------------------
def _packet_answers(packet) -> dict:
    raw = packet.get("answers_json")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError:
            raise ValidationError(f"packet #{packet.get('id')}: answers_json is not valid JSON") from None
    return validate_answers(raw if raw is not None else {"standard": {}, "custom": []})


def _packet_view(packet) -> dict:
    resume = packet["resume"]
    return {
        "id": packet["id"], "posting_id": packet["posting_id"], "status": packet["status"], "ats": packet["ats"],
        "generic": packet["ats"] in GENERIC_ATS, "employer": packet["employer"], "title": packet["title"],
        "apply_url": packet["apply_url"], "match_key": packet["match_key"],
        "account_email": packet.get("account_email"), "prepared_at": packet["prepared_at"],
        "prefilled_at": packet.get("prefilled_at"),
        "approved_at": packet.get("approved_at"),
        "pressed_at": packet.get("pressed_at"),         # last time PURA pressed Submit for it (any approval), else None
        "resume": {"filename": resume["filename"], "sha256": resume["sha256"], "size": resume["size"],
                   "url": f"/api/v1/packets/{packet['id']}/resume"},
    }


def merge_for_match(profile: dict, packet: dict) -> dict:
    """The GET /packets/match 200 `data`: packet view, identity-only profile, merged answers (packet wins)."""
    own = _packet_answers(packet)
    standard = validate_standard(profile.get("standard") or {})
    custom = validate_custom(profile.get("custom") or [])
    identity = {k: copy.deepcopy(v) for k, v in profile.items() if k not in IDENTITY_EXCLUDED}
    return {
        "packet": _packet_view(packet),
        "profile": identity,
        "answers": {"standard": {**standard, **own["standard"]}, "custom": own["custom"] + custom},
    }


# ---- fill report (contract 3.4) ----------------------------------------------------------------------------------
def _nullable_text(where, value, limit):
    if value is not None:
        _text(where, value, limit=limit)
    return value


def _choice(where, value, allowed, nullable=False):
    if (value is None and nullable) or value in allowed:
        return value
    raise ValidationError(f"{where}: must be one of: {', '.join(allowed)}" + (" or null" if nullable else ""))


_REPORT_ITEMS = {
    "filled": {
        "label": lambda w, v: _text(w, v, required=True, limit=300),
        "category": lambda w, v: _nullable_text(w, v, 60),
        "value": lambda w, v: _text(w, v, limit=2000),
        "source": lambda w, v: _choice(w, v, FILL_SOURCES, nullable=True),
    },
    "unmatched": {
        "label": lambda w, v: _text(w, v, required=True, limit=300),
        "category": lambda w, v: _nullable_text(w, v, 60),
        "reason": lambda w, v: _choice(w, v, UNMATCHED_REASONS),
    },
}


def _report_list(name, value) -> list[dict]:
    spec = _REPORT_ITEMS[name]
    if not isinstance(value, list):
        raise ValidationError(f"{name}: expected a list")
    if len(value) > MAX_REPORT_ITEMS:
        raise ValidationError(f"{name}: at most {MAX_REPORT_ITEMS} items")
    out = []
    for i, item in enumerate(value):
        where = f"{name}[{i}]"
        if not isinstance(item, dict) or set(item) != set(spec):
            raise ValidationError(f"{where}: expected exactly the keys {', '.join(spec)}")
        out.append({key: check(f"{where}.{key}", item[key]) for key, check in spec.items()})
    return out


def validate_report(body) -> dict:
    """The POST /packets/<id>/prefilled body (contract 3.4). Returns a new dict {url, filled, unmatched}."""
    if not isinstance(body, dict):
        raise ValidationError("expected a JSON object with url, filled and unmatched")
    extra = sorted(set(body) - {"url", "filled", "unmatched"})
    if extra:
        raise ValidationError(f"unknown key '{extra[0]}'; send url, filled and unmatched")
    for key in ("filled", "unmatched"):
        if key not in body:
            raise ValidationError(f"{key}: required (it may be an empty list)")
    return {"url": check_http_url(body.get("url")), "filled": [_redact(i) for i in _report_list("filled", body["filled"])],
            "unmatched": _report_list("unmatched", body["unmatched"])}


def _redact(item: dict) -> dict:
    """A filled EEO field keeps its label and category; its value is never stored (value None)."""
    category = item["category"] or ""
    if category in EEO_KEYS or is_eeo_text(category) or is_eeo_text(item["label"]):
        return {**item, "value": None}
    return item
