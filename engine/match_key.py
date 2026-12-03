"""match_key and detect_ats: map a job-application URL to the key a packet is stored under (contract section 6).

The tracker computes the key twice: from a packet's apply_url when the packet is saved, and from the raw tab URL the
extension sends to GET /api/v1/packets/match. Both go through match_key, so URL variants (locale prefix, tracking
query, fragment, upper case, trailing slash, Workday /apply/...) give the same key. Standard library only.
"""
from __future__ import annotations

import re
import urllib.parse
from dataclasses import dataclass

_DIGITS = re.compile(r"^\d+$")
_UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_UUID_RE = re.compile(rf"^{_UUID}$")
_GH_JOB = re.compile(r"^/[^/]+/jobs/(\d+)(?:/.*)?$")
_ASHBY_JOB = re.compile(rf"^/[^/]+/({_UUID})(?:/.*)?$")
_WD_REQ = re.compile(r"_([a-z0-9][a-z0-9-]*)$")
_ICIMS_JOB = re.compile(r"^/jobs/(\d+)(?:/|$)")
_AMAZON_JOB = re.compile(r"/jobs/(\d+)(?:/|$)")
_EIGHTFOLD_JOB = re.compile(r"^/careers/job/(\d+)(?:/|$)")
_APPLY_TAIL = ("/apply", "/application")
WORKDAY_SUFFIXES = (".myworkdayjobs.com", ".myworkdaysite.com")


@dataclass(frozen=True)
class _Url:
    host: str      # lower case, no leading www., no port
    path: str      # lower case, repeated / collapsed
    query: dict    # lower-case key -> first value


def _parse(url) -> _Url:
    """Rule 0. Raises ValueError for anything that is not an absolute http(s) URL with a host."""
    if not isinstance(url, str) or not url.strip():
        raise ValueError("url must be a non-empty string")
    try:
        parts = urllib.parse.urlsplit(url.strip())
        host = parts.hostname
    except ValueError as e:
        raise ValueError(f"unparsable url: {e}") from None
    if parts.scheme not in ("http", "https"):
        raise ValueError("url scheme must be http or https")
    host = (host or "").lower().removeprefix("www.")
    if not host:
        raise ValueError("url has no host")
    path = re.sub(r"/{2,}", "/", parts.path.lower())
    query = {}
    for k, v in urllib.parse.parse_qsl(parts.query):
        query.setdefault(k.lower(), v)
    return _Url(host, path, query)


def _is_greenhouse_host(host: str) -> bool:
    return host == "greenhouse.io" or host.endswith(".greenhouse.io")


def _greenhouse(u: _Url) -> str | None:
    jid = u.query.get("gh_jid", "")
    if _DIGITS.match(jid):
        return f"greenhouse/{jid}"
    if not _is_greenhouse_host(u.host):
        return None
    m = _GH_JOB.match(u.path)
    if m:
        return f"greenhouse/{m[1]}"
    token = u.query.get("token", "")
    if u.path.rstrip("/") == "/embed/job_app" and _DIGITS.match(token):
        return f"greenhouse/{token}"
    return None


def _ashby(u: _Url) -> str | None:
    jid = u.query.get("ashby_jid", "").lower()
    if _UUID_RE.match(jid):
        return f"ashby/{jid}"
    if u.host == "jobs.ashbyhq.com":
        m = _ASHBY_JOB.match(u.path)
        if m:
            return f"ashby/{m[1]}"
    return None


def _workday(u: _Url) -> str | None:
    if not u.host.endswith(WORKDAY_SUFFIXES):
        return None
    segments = [s for s in u.path.split("/") if s]
    if "job" not in segments:
        return None
    req = None
    for seg in segments[segments.index("job") + 1:]:
        m = _WD_REQ.search(seg)
        if m:
            req = m[1]          # the last segment with _<req> wins
    return f"{u.host}/_{req}" if req else None


def _icims(u: _Url) -> str | None:
    if not u.host.endswith(".icims.com"):
        return None
    m = _ICIMS_JOB.match(u.path)
    return f"{u.host}/jobs/{m[1]}" if m else None


def _is_amazon_host(host: str) -> bool:
    return host == "amazon.jobs" or host.endswith(".amazon.jobs")


def _amazon(u: _Url) -> str | None:
    if not _is_amazon_host(u.host):
        return None
    m = _AMAZON_JOB.search(u.path)
    return f"amazon.jobs/jobs/{m[1]}" if m else None


def _is_eightfold_host(host: str) -> bool:
    return host == "apply.careers.microsoft.com" or host.endswith(".eightfold.ai")


def _eightfold(u: _Url) -> str | None:
    if not _is_eightfold_host(u.host):
        return None
    m = _EIGHTFOLD_JOB.match(u.path)
    if m:
        return f"{u.host}/job/{m[1]}"
    pid = u.query.get("pid", "")
    return f"{u.host}/job/{pid}" if _DIGITS.match(pid) else None


def _generic(u: _Url) -> str:
    path = u.path.rstrip("/")
    while path.endswith(_APPLY_TAIL):
        path = path[: path.rfind("/")]
    return u.host + path.rstrip("/")


_RULES = (_greenhouse, _ashby, _workday, _icims, _amazon, _eightfold)


def match_key(url: str) -> str:
    """The packet key for a URL (contract section 6). Raises ValueError for a non-http(s) or unparsable URL."""
    u = _parse(url)
    for rule in _RULES:
        key = rule(u)
        if key:
            return key
    return _generic(u)


def host_of(url: str) -> str:
    """The rule-0 host of a URL: lower case, no leading www., no port. Raises ValueError like match_key."""
    return _parse(url).host


def query_id_host(url: str) -> str | None:
    """The tab's host when its key comes only from a query job id (gh_jid / ashby_jid, rules 1a and 2a) on a host
    that is not the ATS's own (contract v1.1, 12(2)); otherwise None. On any other host, rules 1b, 1c and 2b cannot
    apply, so a greenhouse/ or ashby/ key there can only have come from the query id."""
    u = _parse(url)
    if _is_greenhouse_host(u.host) or u.host == "jobs.ashbyhq.com":
        return None
    return u.host if match_key(url).startswith(("greenhouse/", "ashby/")) else None


def detect_ats(url: str) -> str:
    """The ATS a URL belongs to: one of the packets.ats values (contract section 2). Raises ValueError like match_key."""
    u = _parse(url)
    if _greenhouse(u) or _is_greenhouse_host(u.host):
        return "greenhouse"
    if _ashby(u) or u.host == "jobs.ashbyhq.com":
        return "ashby"
    checks = (
        (u.host.endswith(WORKDAY_SUFFIXES), "workday"),
        (u.host.endswith(".icims.com"), "icims"),
        (_is_amazon_host(u.host), "amazon"),
        (_is_eightfold_host(u.host), "eightfold"),
        (u.host == "jobs.lever.co", "lever"),
        (u.host == "google.com" and u.path.startswith("/about/careers"), "google"),
    )
    return next((ats for hit, ats in checks if hit), "other")
