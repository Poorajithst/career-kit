"""Autofill endpoints for the browser extension (autofill-contract.md 3.1-3.6), registered on the API blueprint.

  GET  /api/v1/profile                     profile.yaml, only once the user has approved it
  GET  /api/v1/packets/match?url=...       the open packet for the tab's URL, merged with the profile
  GET  /api/v1/packets/<id>/resume         the frozen resume PDF, after its SHA-256 is checked
  POST /api/v1/packets/<id>/prefilled      the fill report (repeatable)
  POST /api/v1/packets/<id>/submitted      log the send (the only HTTP path that does)
  POST /api/v1/packets/<id>/claim          take one of today's auto-submit slots for an approved packet

Bearer auth, the Host check and the envelope come from security.py / api.py. The logic lives in repo_packets and
autofill; these handlers only translate.
"""
from __future__ import annotations

import hashlib
import io
import re

from flask import current_app, request, send_file

import autofill
import match_key as mk
import repo
import automation
import repo_packets

from . import security
from .api import _body, _repo, bp, ok

_PLAIN_NAME = re.compile(r"^[A-Za-z0-9._ ()-]{1,200}$")
MAX_REPORT_BYTES = 256 * 1024
CANDIDATE_KEYS = ("posting_id", "employer", "title", "status", "ats", "prepared_at")


@bp.get("/profile")
def profile():
    return ok(autofill.load_profile(current_app.config["PROFILE_PATH"]))


def _candidate(pk) -> dict:
    return {"packet_id": pk["id"], **{k: pk[k] for k in CANDIDATE_KEYS}}


def _no_open(rows):
    detail = "; ".join(f"packet #{r['id']} for this page is {r['status']}" for r in rows)
    return security.api_error(404, "no_open_packet", detail)


def _needs_pick(url, row) -> str | None:
    """Contract v1.1 12(2): the tab host when this match came only from a query job id on a host that is neither
    the ATS's nor the host of the packet's apply_url (a lookalike page could carry a public job id); else None."""
    tab_host = mk.query_id_host(url)
    return tab_host if tab_host is not None and mk.host_of(row["apply_url"]) != tab_host else None


def _matched(row, *, site_only=False):
    """The 200 `data` for one packet, with the automation state read from settings.yaml on this request. A packet
    served by a site match (kit-1.5) is fill-only: never eligible for auto-submit."""
    data = autofill.merge_for_match(autofill.load_profile(current_app.config["PROFILE_PATH"]), row)
    state = _repo().automation_for(row, automation.load(current_app.config["SETTINGS_PATH"]))
    data["automation"] = {**state, "eligible": False} if site_only else state
    return ok(data)


def _site_match(url, picked):
    """No packet has the page's key: offer the open packets on the same host as candidates, and serve one only
    when the user picked it (contract 3.2, kit-1.5)."""
    site = _repo().open_packets_on_site(url)
    if picked is not None:
        chosen = [r for r in site if str(r["id"]) == picked.strip()]
        if not chosen:
            return security.api_error(404, "no_packet", f"packet #{picked} is not an open packet on this site")
        return _matched(chosen[0], site_only=True)
    if not site:
        return security.api_error(404, "no_packet", "no packet matches this page; prepare one with ct.py packet")
    n = len(site)
    msg = (f"no packet has this page's address; {n} open packet{'s' if n > 1 else ''} on {mk.host_of(url)}: "
           "pick the one you are applying to")
    return security.api_error(409, "ambiguous_match", msg, data={"candidates": [_candidate(r) for r in site]})


@bp.get("/packets/match")
def match_packet():
    """Check order (contract 3.2): token -> url (400) -> profile (409) -> match."""
    url = request.args.get("url", "")
    rows = _repo().match_packets(url)
    autofill.load_profile(current_app.config["PROFILE_PATH"])      # 409 profile_not_approved before any match
    picked = request.args.get("packet_id")
    if not rows:
        return _site_match(url, picked)
    open_rows = [r for r in rows if r["status"] in repo_packets.OPEN_STATUSES]
    if picked is not None:
        chosen = [r for r in open_rows if str(r["id"]) == picked.strip()]
        if not chosen:
            return security.api_error(404, "no_packet", f"packet #{picked} is not an open packet for this page")
        return _matched(chosen[0])
    if not open_rows:
        return _no_open(rows)
    host = _needs_pick(url, open_rows[0]) if len(open_rows) == 1 else None
    if len(open_rows) > 1 or host:
        msg = (f"1 packet matches this page only by its job id, and this page is on {host}, not the packet's site; "
               "pick it to confirm") if host else f"{len(open_rows)} packets match this page; pick one"
        return security.api_error(409, "ambiguous_match", msg, data={"candidates": [_candidate(r) for r in open_rows]})
    return _matched(open_rows[0])


@bp.get("/packets/<int:packet_id>/resume")
def packet_resume(packet_id):
    """The frozen copy, served from the bytes whose SHA-256 was just checked (contract 3.3)."""
    r = _repo()
    pk = r.packet_view(packet_id)
    path, _ = r.verify_frozen(pk)
    data = path.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    if sha != pk["resume_sha256"]:
        raise repo.sha_mismatch(pk["resume_sha256"], sha)
    name = pk["resume"]["filename"]
    resp = send_file(io.BytesIO(data), mimetype="application/pdf", as_attachment=True, download_name=name,
                     conditional=False, etag=False, max_age=0)
    if _PLAIN_NAME.match(name):
        resp.headers["Content-Disposition"] = f'attachment; filename="{name}"'
    resp.headers["X-Resume-SHA256"] = sha
    resp.headers["Cache-Control"] = "no-store"
    return resp


@bp.post("/packets/<int:packet_id>/prefilled")
def packet_prefilled(packet_id):
    """A fill report is at most 256 KB (413 too_large), checked before the JSON is parsed."""
    size = request.content_length if request.content_length is not None else len(request.get_data(cache=True))
    if size > MAX_REPORT_BYTES:
        return security.api_error(413, "too_large", f"a fill report is at most {MAX_REPORT_BYTES // 1024} KB")
    return ok(_repo().mark_prefilled(packet_id, _body(), actor="extension"))


@bp.post("/packets/<int:packet_id>/submitted")
def packet_submitted(packet_id):
    body = _body()
    extra = sorted(set(body) - {"url", "mode"})
    if extra:
        raise repo.ValidationError(f"unknown key '{extra[0]}'; send {{}} or {{\"url\"?: \"<tab url>\", "
                                   f"\"mode\"?: \"manual\" | \"auto\"}}")
    mode = body.get("mode", "manual")
    if not isinstance(mode, str):
        raise repo.ValidationError("mode must be a string: manual or auto")
    return ok(_repo().submit_packet(packet_id, actor="extension", url=body.get("url"), mode=mode))


@bp.post("/packets/<int:packet_id>/claim")
def packet_claim(packet_id):
    """Check order (contract 3.6): token -> packet (404) -> auto-submit on (409) -> approved -> posting open -> ATS
    -> cap. `url` is validated as a string and not stored."""
    body = _body()
    extra = sorted(set(body) - {"url"})
    if extra:
        raise repo.ValidationError(f"unknown key '{extra[0]}'; send {{}} or {{\"url\": \"<tab url>\"}}")
    if "url" in body and not isinstance(body["url"], str):
        raise repo.ValidationError("url must be a string")
    return ok(_repo().claim_auto_submit(packet_id, automation=automation.load(current_app.config["SETTINGS_PATH"]),
                                        actor="extension"))
