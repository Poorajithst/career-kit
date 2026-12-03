"""Helpers shared by the HTML page modules (today, postings, pipeline, employers, plan).

Every UI write is a plain form POST that works without JavaScript (POST -> 303 redirect back, with a flash).
When app.js submits a form with fetch it adds "X-Fragment: 1"; the view then returns only the changed piece of
HTML, which app.js swaps into the page.
"""
from __future__ import annotations

import datetime as dt
import re
from urllib.parse import urlsplit

from flask import current_app, flash, redirect, render_template, request

import repo

from . import wagelens

# Human labels for enum values. Anything missing falls back to "snake_case" -> "Snake case".
LABELS = {
    "hm_screen": "Hiring manager",
    "recruiter_screen": "Recruiter screen",
    "candidate_stated": "Candidate stated",
    "to_contact": "To contact",
    "SPONSORS": "Sponsors", "LIKELY": "Likely", "UNCLEAR": "Unclear", "AVOID": "Avoid", "UNSCREENED": "Unscreened",
}
CLOSED_STAGES = ("accepted", "rejected", "withdrawn", "ghosted")
OPEN_TASK_STATUSES = ("todo", "doing", "blocked")
_SAFE_NEXT = re.compile(r"^/(?![/\\])[\x21-\x7e]*$")


def the_repo() -> repo.Repo:
    return current_app.config["REPO"]


def label(value) -> str:
    if value is None or value == "":
        return ""
    value = str(value)
    return LABELS.get(value, value.replace("_", " ").capitalize())


def is_fragment() -> bool:
    return request.headers.get("X-Fragment") == "1"


def safe_next(default: str) -> str:
    """The form's `next` field if it is a same-site path (no scheme, no host, no //), else `default`."""
    nxt = (request.form.get("next") or "").strip()
    if nxt and _SAFE_NEXT.match(nxt):
        parts = urlsplit(nxt)
        if not parts.scheme and not parts.netloc:
            return nxt
    return default


def here() -> str:
    """Current path plus query string, for a form's hidden `next` field.

    A page rendered as the answer to a POST (a build result, a swapped fragment) has no GET-able URL of its own,
    so its forms return to the page the POST came from (that form's own `next`), else to Today."""
    if request.method != "GET":
        return safe_next("/")
    path = request.full_path
    return path[:-1] if path.endswith("?") else path


def pick(fields) -> dict:
    """Only the listed form fields that were sent. Values are validated later by the repository."""
    return {f: request.form.get(f, "") for f in fields if f in request.form}


def done(message: str, default: str, fragment_template: str | None = None, **ctx):
    """Finish a successful write: the fragment for fetch requests, else flash + 303 redirect back."""
    if is_fragment() and fragment_template:
        resp = current_app.make_response(render_template(fragment_template, **ctx))
        resp.headers["X-Fragment"] = "1"
        return resp
    flash(message, "ok")
    return redirect(safe_next(default), code=303)


def is_safe_url(url) -> bool:
    """Only http(s) links are rendered as links (a javascript: URL in a posting must never become an href)."""
    try:
        parts = urlsplit((url or "").strip())
    except ValueError:
        return False
    return parts.scheme in ("http", "https") and bool(parts.netloc)


def days_until(value):
    """Whole days from today to an ISO date string (negative = past), or None."""
    try:
        return (dt.date.fromisoformat(str(value)) - dt.date.today()).days
    except (TypeError, ValueError):
        return None


def nice_date(value) -> str:
    """'2026-12-04' -> '4 Dec' (this year) or '4 Dec 2027'."""
    try:
        d = dt.date.fromisoformat(str(value))
    except (TypeError, ValueError):
        return value or ""
    return d.strftime("%-d %b") if d.year == dt.date.today().year else d.strftime("%-d %b %Y")


def local_date(stamp) -> str:
    """'2026-11-30T02:04:05Z' (UTC) -> the local ISO date ('2026-11-29' in a US time zone), for nice_date. Bad input: ''."""
    try:
        return dt.datetime.fromisoformat(str(stamp).replace("Z", "+00:00")).astimezone().date().isoformat()
    except (TypeError, ValueError):
        return ""


def _person_or_none():
    import person

    from . import me
    try:
        return me.get()
    except (person.MissingSettings, person.SettingsError):
        return None


def lottery_route() -> bool:
    """True when the user registers in the H-1B lottery (route cap_subject or both, not yet counted against the
    cap): only then do wage-level lottery entries mean anything. Cap-exempt employers are not in the lottery, and a
    user already counted against the cap skips it."""
    p = _person_or_none()
    return bool(p) and p.route in ("cap_subject", "both") and not p.cap_counted


def default_soc() -> str:
    p = _person_or_none()
    return p.default_soc if p else ""


def install(app):
    app.jinja_env.filters["label"] = label
    app.jinja_env.filters["local_date"] = local_date
    app.jinja_env.filters["nice_date"] = nice_date
    app.jinja_env.filters["days_until"] = days_until
    app.jinja_env.globals.update(lottery_route=lottery_route, default_soc=default_soc)
    app.jinja_env.globals.update(here=here, is_safe_url=is_safe_url, money=wagelens.money,
                                   gate_label=wagelens.GATE_LABELS.get, today_iso=lambda: dt.date.today().isoformat())
