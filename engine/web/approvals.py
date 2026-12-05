"""Approvals: the one place a packet is approved for auto-submit. A CSRF-protected form POST by the user; no API
route, token or CLI command approves (Claude only prepares packets and reads this digest).

Approve and revoke also need the fetch-metadata headers a browser sends for a form the user clicked (R18): Claude does
not approve; only you do, on the Approvals page. A script that read the CSRF token still gets 403."""
from __future__ import annotations

from flask import abort, current_app, flash, redirect, render_template, request, url_for

import automation
import repo

from . import ui
from .pages import bp


def _automation() -> automation.Automation:
    return automation.load(current_app.config["SETTINGS_PATH"])   # read on every request: no cache


def _status_line(auto: automation.Automation, used: int) -> str:
    if auto.problem:
        return f"Auto-submit is off: {auto.problem}"
    if not auto.auto_submit:
        return "Auto-submit is off. Turn it on with /setup automation."
    return f"Auto-submit is on: {used} of {auto.daily_cap} used today"


@bp.get("/approvals")
def approvals():
    auto = _automation()
    digest = ui.the_repo().approval_digest(auto)
    return render_template(
        "approvals.html", title="Approvals", active="approvals", auto=auto, digest=digest,
        status_line=_status_line(auto, digest["used_today"]), can_approve=auto.auto_submit and not auto.problem,
        ats_list=automation.AUTO_SUBMIT_ATS)


# What Chrome, Firefox and Safari send when the user presses a form's button on a page of this origin.
USER_CLICK = (("Sec-Fetch-Site", "same-origin"), ("Sec-Fetch-Mode", "navigate"), ("Sec-Fetch-User", "?1"))


def _check_user_click():
    if any(request.headers.get(name) != value for name, value in USER_CLICK):
        abort(403, description="Approve from the Approvals page in your browser.")


def _act(message: str, call):
    _check_user_click()
    try:
        call()
    except repo.RepoError as e:            # conflicts, and resume_missing (a NotFoundError): a flash, not a 404 page
        flash(str(e), "error")
    else:
        flash(message, "ok")
    return redirect(url_for("ui.approvals"))


@bp.post("/approvals/<int:packet_id>/approve")
def approve(packet_id: int):
    r = ui.the_repo()
    return _act("Approved. PURA can submit it from the side panel, within your daily cap.",
                lambda: r.approve_packet(packet_id, automation=_automation(), actor="user"))


@bp.post("/approvals/<int:packet_id>/revoke")
def revoke(packet_id: int):
    r = ui.the_repo()
    return _act("Approval revoked. You submit this one yourself.",
                lambda: r.revoke_packet(packet_id, actor="user"))
