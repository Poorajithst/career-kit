"""People: contacts with referral status, the interaction log and the next follow-up."""
from __future__ import annotations

from flask import abort, render_template, request, url_for

import repo

from . import ui
from .pages import bp

ADD_FIELDS = ("name", "employer_id", "relation", "channel", "status", "next_date", "notes")
EDIT_FIELDS = ADD_FIELDS + ("last_contact",)
LOG_FIELDS = ("date", "kind", "summary")


def _by_follow_up(c):
    """Follow-ups due soonest first; contacts with no date last."""
    return (c["next_date"] is None, c["next_date"] or "", c["name"].lower())


def _contact_or_404(contact_id):
    try:
        return ui.the_repo().get("contacts", contact_id)
    except repo.NotFoundError:
        abort(404, description=f"Contact #{contact_id} does not exist.")


@bp.get("/people")
def people():
    r = ui.the_repo()
    status = request.args.get("status", "")
    meta = r.meta("contacts")
    statuses = meta["enums"]["status"]
    rows = sorted(r.list("contacts"), key=_by_follow_up)
    total = len(rows)
    if status in statuses:
        rows = [c for c in rows if c["status"] == status]
    else:
        status = ""
    employers = r.list("employers", order="name")
    return render_template("people.html", title="People", active="people", rows=rows, total=total, status=status,
                           statuses=statuses, relations=meta["enums"]["relation"], employers=employers,
                           names={e["id"]: e["name"] for e in employers})


@bp.post("/people")
def add_contact():
    row = ui.the_repo().create("contacts", ui.pick(ADD_FIELDS))
    return ui.done(f"{row['name']} added.", url_for("ui.contact", contact_id=row["id"]))


@bp.get("/people/<int:contact_id>")
def contact(contact_id):
    c = _contact_or_404(contact_id)
    r = ui.the_repo()
    meta = r.meta("contacts")
    log = sorted(r.list("interactions", {"contact_id": contact_id}), key=lambda i: (i["date"], i["id"]), reverse=True)
    return render_template("contact.html", title=c["name"], active="people", c=c, log=log,
                           statuses=meta["enums"]["status"], relations=meta["enums"]["relation"],
                           kinds=r.meta("interactions")["enums"]["kind"], employers=r.list("employers", order="name"))


@bp.post("/people/<int:contact_id>")
def edit_contact(contact_id):
    row = ui.the_repo().update("contacts", contact_id, ui.pick(EDIT_FIELDS))
    return ui.done(f"{row['name']} saved.", url_for("ui.contact", contact_id=row["id"]))


@bp.post("/people/<int:contact_id>/log")
def log_interaction(contact_id):
    """Log the contact: an interaction row, then last_contact moves to its date and an optional follow-up is set."""
    c = _contact_or_404(contact_id)
    r = ui.the_repo()
    data = ui.pick(LOG_FIELDS)
    data["contact_id"] = contact_id
    if not data.get("date"):
        data["date"] = repo.local_today()
    changes = {"last_contact": data["date"]}
    if request.form.get("next_date"):
        changes["next_date"] = request.form["next_date"]
    # Validate both writes before making either, so a bad field cannot leave the log and the contact out of step.
    r.clean("interactions", data, creating=True)
    r.clean("contacts", changes)
    r.create("interactions", data)
    r.update("contacts", contact_id, changes)
    return ui.done(f"Logged with {c['name']}.", url_for("ui.contact", contact_id=contact_id))
