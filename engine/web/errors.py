"""Error handling for the HTML side: plain-words form errors, a kept draft of what was typed, and error pages.

The API keeps its JSON envelope and the repository's own messages; only the pages translate them.

A plain form post that fails validation goes back to the page it came from (its `next` field). A form that
sends `form_id` (see the form_keys macro) gets its message shown inside the form, with what was typed kept, and
the page scrolls to it (#form_id). Other forms get the message as a flash at the top of the page.
"""
from __future__ import annotations

import datetime as dt
import re
import time

from flask import flash, redirect, render_template, request, session, url_for
from werkzeug.exceptions import HTTPException

import pack
import person
import repo

from . import security, ui

DRAFT_KEY = "form_draft"
DRAFT_TTL = 300            # seconds; an unread draft never resurfaces on a later visit
MAX_DRAFT = 1500           # characters kept in the session cookie
_FORM_ID = re.compile(r"^[a-z][a-z0-9-]{0,40}$")
_NOT_KEPT = {"csrf_token", "next", "form_id"}

FIELD_WORDS = {
    "name": "a name", "title": "a title", "claim": "the claim", "source": "the source", "kind": "a kind",
    "date": "the date", "due": "the due date", "next_date": "the next follow-up date",
    "last_contact": "the last contact date", "source_date": "the source date", "fit": "a fit from 1 to 5",
    "decision": "a decision", "stage": "a stage", "status": "a status", "relation": "a relation",
    "wage_level": "a wage level", "base_offer": "the base offer", "posting_id": "a posting",
    "employer_id": "an employer", "verdict": "a verdict", "priority": "a priority", "track": "a track",
    "summary": "a summary", "reason": "a reason", "owner": "an owner", "file": "a built PDF",
}

PAGE_TITLES = {400: "That request was not valid", 403: "Not allowed", 404: "Page not found",
               405: "That page cannot be opened this way", 413: "That upload is too large"}
PAGE_LINES = {404: "That page does not exist.", 405: "Open it from the menu instead of the address bar."}


def _words(col: str) -> str:
    return FIELD_WORDS.get(col, "the " + col.replace("_", " "))


def _required(m):
    cols = [c.strip() for c in m[1].split(",") if c.strip()]
    return "Add " + " and ".join(_words(c) for c in cols) + ".", (cols[0] if cols else None)


def _between(m):
    if m[1] == "fit":
        return "Pick a fit from 1 to 5.", "fit"
    return f"Enter {_words(m[1])} between {m[2]} and {m[3]}.", m[1]


_RULES = (
    (r"^\w+: required field\(s\) missing: (.+)$", _required),
    (r"^(\w+) cannot be empty$", lambda m: (f"Add {_words(m[1])}.", m[1])),
    (r"^decision must be one of", lambda m: ("Pick a decision: Apply, Apply as stretch or Skip with reason.", "decision")),
    (r"^(\w+) must be one of", lambda m: (f"Pick {_words(m[1])} from the list.", m[1])),
    (r"^fit is required", lambda m: ("Pick a fit from 1 to 5.", "fit")),
    (r"^(\w+) must be between (\S+) and (\S+)", _between),
    (r"^(\w+): expected a date as YYYY-MM-DD", lambda m: (
        f"Enter {_words(m[1])} as a date, for example {dt.date.today().isoformat()}.", m[1])),
    (r"^(\w+): expected a whole number", lambda m: (f"Enter {_words(m[1])} as a whole number.", m[1])),
    (r"^(\w+): longer than (\d+) characters", lambda m: (f"Shorten {_words(m[1])}: the limit is {m[2]} characters.", m[1])),
    (r"^give a reason when skipping", lambda m: ("Skip with reason: give a reason, so the call can be checked later.",
                                                 "reason")),
    (r"^select at least one posting", lambda m: ("Tick at least one posting to skip.", None)),
    (r"^choose one of the built PDFs", lambda m: ("Choose one of the built PDFs.", "file")),
)
_COMPILED = tuple((re.compile(p), fn) for p, fn in _RULES)


def human(message: str) -> tuple[str, str | None]:
    """(plain-words message, field name or None) for a repository validation message."""
    message = str(message or "").strip()
    for pattern, fn in _COMPILED:
        m = pattern.match(message)
        if m:
            return fn(m)
    return (message[:1].upper() + message[1:]) or "Something in the form was not valid.", None


def stash_draft(form_id: str, message: str, field: str | None) -> None:
    """Keep what was typed (bounded) so the form can show it again next to the message."""
    fields, used = {}, 0
    for key in request.form:
        if key in _NOT_KEPT:
            continue
        value = request.form.get(key, "")[: max(MAX_DRAFT - used, 0)]
        fields[key] = value
        used += len(value)
    session[DRAFT_KEY] = {"form": form_id, "fields": fields, "message": message, "field": field, "at": int(time.time())}


def draft(form_id: str) -> dict:
    """The kept draft for this form ({} if none): {form, fields, message, field}. Read once."""
    d = session.get(DRAFT_KEY)
    if not d or d.get("form") != form_id:
        return {}
    session.pop(DRAFT_KEY, None)
    if time.time() - d.get("at", 0) > DRAFT_TTL:
        return {}
    return d


def _fragment_error(message, status):
    """Error for a fetch() form submit: a small message app.js shows next to the form (nothing is swapped)."""
    return render_template("_form_error.html", message=message), status, {"X-Fragment": "1"}


def _form_back(e):
    """A failed plain form post: back to the page it came from, with the reason in plain words."""
    message, field = human(str(e))
    target = ui.safe_next(url_for("ui.today"))
    form_id = (request.form.get("form_id") or "").strip()
    if _FORM_ID.match(form_id):
        stash_draft(form_id, message, field)
        return redirect(target if "#" in target else f"{target}#{form_id}", code=303)
    flash(f"Not saved: {message}", "error")
    return redirect(target, code=303)


def http_error(e):
    if security._is_api():
        codes = {400: "bad_request", 401: "unauthorized", 403: "forbidden", 404: "not_found",
                 405: "method_not_allowed", 413: "too_large", 415: "unsupported_media_type"}
        return security.api_error(e.code or 500, codes.get(e.code, "error"), e.description or e.name)
    if ui.is_fragment():
        return _fragment_error(e.description or e.name, e.code)
    own = e.description if e.description and e.description != type(e).description else None
    line = own or PAGE_LINES.get(e.code) or "The request could not be completed."
    return render_template("error.html", title=PAGE_TITLES.get(e.code, "Something went wrong"), message=line,
                           active=None), e.code


def repo_error(e):
    # isinstance, so subclasses (autofill.ProfileError is a ConflictError) keep their family's status.
    status = 404 if isinstance(e, repo.NotFoundError) else 409 if isinstance(e, repo.ConflictError) else 400
    if security._is_api():
        code = getattr(e, "code", None) or {404: "not_found", 409: "conflict"}.get(status, "validation")
        return security.api_error(status, code, str(e))
    if ui.is_fragment():
        return _fragment_error(human(str(e))[0], status)
    if request.method == "POST" and status != 404:
        return _form_back(e)
    title = "Not found" if status == 404 else "That change was not saved"
    return render_template("error.html", title=title, message=human(str(e))[0], active=None), status


def missing_settings(e):
    """No me/settings.yaml yet: say which file is missing and how to make it, instead of a traceback."""
    message = f"Your settings file is missing: {e.path}. Open Claude Code in the kit folder and run /setup."
    if security._is_api():
        return security.api_error(503, "setup_needed", message)
    return render_template("error.html", title="Setup needed", message=message, active=None), 503


def bad_settings(e):
    """me/settings.yaml exists but cannot be read: name the file and the problem, instead of a 500."""
    message = f"Your settings file has a problem: {e}"
    if security._is_api():
        return security.api_error(503, "settings_invalid", message)
    return render_template("error.html", title="Settings need fixing", message=message, active=None), 503


def bad_pack(e):
    """me/pack.yaml exists but cannot be used: name the file and the problems, instead of a 500."""
    message = str(e)   # already names the file, lists the problems one per line and ends with the /setup pack hint
    if security._is_api():
        return security.api_error(503, "pack_invalid", message)
    return render_template("error.html", title="Pack needs fixing", message=message, active=None,
                           multiline=True), 503


def install(app):
    app.jinja_env.globals["draft"] = draft
    app.register_error_handler(HTTPException, http_error)
    app.register_error_handler(repo.RepoError, repo_error)
    app.register_error_handler(person.MissingSettings, missing_settings)
    app.register_error_handler(person.SettingsError, bad_settings)
    app.register_error_handler(pack.PackError, bad_pack)

    @app.errorhandler(Exception)
    def unexpected(e):
        if isinstance(e, HTTPException):
            return http_error(e)
        app.logger.exception("unhandled error on %s %s", request.method, request.path)
        if security._is_api():
            return security.api_error(500, "server_error", "unexpected server error; see the terminal running web.py")
        return render_template("error.html", title="Something went wrong", message=None, active=None), 500
