"""Request guards for the local web app.

  - Host check: only 127.0.0.1:<port> and localhost:<port> are served (blocks DNS rebinding).
  - API auth: every /api/ request needs "Authorization: Bearer <token>". Header-only, never a cookie, so a
    malicious page cannot ride on the browser's credentials (the API is CSRF-safe by construction). The scoped
    token in me/.autofill_token (the extension's) opens only the six autofill endpoints (AUTOFILL_ENDPOINTS).
  - CSRF: every UI write (POST/PUT/PATCH/DELETE outside /api/) needs the session's token, sent as the form field
    csrf_token or the X-CSRF-Token header; cross-site Origin / Sec-Fetch-Site requests are refused outright.
  - Security headers on every response.
"""
from __future__ import annotations

import hmac
import os
import pathlib
import secrets

from flask import abort, current_app, jsonify, request, session

import mira

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
CSRF_KEY = "_csrf"
API_PREFIX = "/api/"


# ---- token file -----------------------------------------------------------------------------------------------
def write_token(path) -> str:
    """Write a fresh random token to `path` with 0600 permissions (atomic replace). Returns the token."""
    path = pathlib.Path(path)
    token = secrets.token_urlsafe(32)
    tmp = path.with_name(path.name + ".tmp")
    tmp.unlink(missing_ok=True)          # a leftover or planted tmp (even a symlink) is removed, never written through
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        os.write(fd, (token + "\n").encode())
    finally:
        os.close(fd)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)
    return token


def load_or_create_token(path) -> str:
    """Read the API token, creating it on first run. Tightens permissions to 0600 if they were looser."""
    path = pathlib.Path(path)
    if path.exists():
        if path.stat().st_mode & 0o077:
            os.chmod(path, 0o600)
        token = path.read_text(encoding="utf-8").strip()
        if len(token) >= 32:
            return token
    return write_token(path)


# ---- guards ---------------------------------------------------------------------------------------------------
def _is_api() -> bool:
    return request.path == API_PREFIX.rstrip("/") or request.path.startswith(API_PREFIX)


def api_error(status, code, message, headers=None, data=None):
    """The error envelope. `data` stays null except where the contract says otherwise (ambiguous_match)."""
    resp = jsonify(ok=False, data=data, error={"code": code, "message": message})
    resp.status_code = status
    for k, v in (headers or {}).items():
        resp.headers[k] = v
    return resp


def check_host():
    allowed = current_app.config["ALLOWED_HOSTS"]
    host = (request.headers.get("Host") or "").strip().lower()
    if host not in allowed:
        msg = "host not allowed; open the app at http://127.0.0.1:%d/" % current_app.config["PORT"]
        if _is_api():
            return api_error(400, "bad_host", msg)
        return msg, 400, {"Content-Type": "text/plain; charset=utf-8"}
    return None


# The five autofill endpoints (contract 3.1-3.5): the only ones the scoped token me/.autofill_token opens.
AUTOFILL_ENDPOINTS = frozenset({"api.profile", "api.match_packet", "api.packet_resume", "api.packet_prefilled",
                                "api.packet_submitted", "api.packet_claim"})


def read_token(path) -> str | None:
    """The token in `path`, or None (moved to mira.py, which has no Flask; kept here for existing callers)."""
    return mira.read_token(path)


def token_kind(sent: str) -> str | None:
    """Constant-time check. "api" for the full API token (any endpoint); "autofill" for the scoped autofill token,
    on the five autofill endpoints only; None otherwise."""
    sent_b = sent.encode()
    if hmac.compare_digest(sent_b, current_app.config["API_TOKEN"].encode()):
        return "api"
    if request.endpoint not in AUTOFILL_ENDPOINTS:
        return None
    scoped = read_token(current_app.config.get("AUTOFILL_TOKEN_FILE"))
    if scoped is not None and hmac.compare_digest(sent_b, scoped.encode()):
        return "autofill"
    return None


def _record_connection(token: str) -> None:
    """Log the extension's first authenticated call per scoped token (once per fingerprint per process). A failure
    (a locked database) is logged and never fails the request."""
    fingerprint = mira.token_fingerprint(token)
    seen = current_app.config.setdefault("MIRA_RECORDED", set())
    if fingerprint in seen:
        return
    try:
        current_app.config["REPO"].record_extension_connected(fingerprint)
    except Exception:  # noqa: BLE001  (a log row must never break a fill)
        current_app.logger.warning("could not record the extension connection", exc_info=True)
        return
    seen.add(fingerprint)


def check_api_token():
    if not _is_api():
        return None
    header = request.headers.get("Authorization", "")
    scheme, _, token = header.partition(" ")
    token = token.strip()
    kind = token_kind(token) if scheme.lower() == "bearer" and token else None
    if kind is None:
        return api_error(401, "unauthorized",
                         "send the header 'Authorization: Bearer <token>'; the token is in me/.api_token",
                         {"WWW-Authenticate": 'Bearer realm="career-campaign"'})
    if kind == "autofill":
        _record_connection(token)
    return None


def csrf_token() -> str:
    """The session's CSRF token, created on first use. Exposed to templates as csrf_token()."""
    if CSRF_KEY not in session:
        session[CSRF_KEY] = secrets.token_urlsafe(32)
    return session[CSRF_KEY]


def _same_origin(origin: str) -> bool:
    allowed = current_app.config["ALLOWED_HOSTS"]
    for scheme in ("http://", "https://"):
        if origin.lower().startswith(scheme):
            return origin[len(scheme):].rstrip("/").lower() in allowed
    return False


def check_csrf():
    if request.method in SAFE_METHODS or _is_api():
        return None
    if request.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none"):
        abort(403, description="This request came from another site and was refused.")
    origin = request.headers.get("Origin")
    if origin and origin != "null" and not _same_origin(origin):
        abort(403, description="This request came from another site and was refused.")
    if origin == "null":
        abort(403, description="This request came from an opaque origin and was refused.")
    sent = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token") or ""
    expected = session.get(CSRF_KEY, "")
    if not expected or not sent or not hmac.compare_digest(sent.encode(), expected.encode()):
        abort(400, description="The form's security token is missing or expired. Reload the page and try again.")
    return None


CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; "
       "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")


def security_headers(resp):
    resp.headers.setdefault("Content-Security-Policy", CSP)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Career-Kit", "1")  # `ct.py mira check` tells the tracker from another program
    resp.headers.setdefault("X-Frame-Options", "DENY")
    # same-origin, not no-referrer: with no-referrer, browsers send "Origin: null" on a plain form POST, which the
    # CSRF check (rightly) refuses. Cross-site requests still get no referrer.
    resp.headers.setdefault("Referrer-Policy", "same-origin")
    resp.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    resp.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
    if _is_api() or request.endpoint in ("ui.settings",):
        resp.headers["Cache-Control"] = "no-store"
    return resp


def install(app):
    """Register the guards in order: host first, then API token, then CSRF."""
    app.before_request(check_host)
    app.before_request(check_api_token)
    app.before_request(check_csrf)
    app.after_request(security_headers)
    app.jinja_env.globals["csrf_token"] = csrf_token
