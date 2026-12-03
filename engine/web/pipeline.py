"""Pipeline: applications in columns by stage. Move a stage; record sponsor confirmation, SOC, wage level, fee
payer, base offer and the next action. Applications are created by Log the send on Resumes (or ct.py sent)."""
from __future__ import annotations

from flask import render_template, request, url_for

import repo

from . import ui
from .pages import bp
from .today import campaign_runway

EDIT_FIELDS = ("stage", "soc", "wage_level", "fee_payer", "base_offer", "next_action", "next_date", "notes")


@bp.get("/pipeline")
def pipeline():
    r = ui.the_repo()
    apps = r.applications_view()
    meta = r.meta("applications")
    columns = [(s, [a for a in apps if a["stage"] == s]) for s in repo.OPEN_STAGES]
    closed = [a for a in apps if a["stage"] in ui.CLOSED_STAGES]
    _, pace = campaign_runway(r)
    return render_template("pipeline.html", title="Pipeline", active="pipeline", columns=columns, closed=closed,
                           pace=pace,
                           total=len(apps), stages=meta["enums"]["stage"], wage_levels=meta["enums"]["wage_level"])


@bp.post("/pipeline/<int:app_id>/stage")
def move_stage(app_id):
    row = ui.the_repo().update("applications", app_id, {"stage": request.form.get("stage", "")}, actor="user")
    return ui.done(f"Application #{row['id']} moved to {ui.label(row['stage']).lower()}.",
                   url_for("ui.pipeline") + f"#app-{row['id']}")


@bp.post("/pipeline/<int:app_id>")
def edit_application(app_id):
    data = ui.pick(EDIT_FIELDS)
    # Checkbox: a hidden "0" is sent first and the box adds "1" when ticked.
    data["sponsor_confirmed"] = "1" if "1" in request.form.getlist("sponsor_confirmed") else "0"
    row = ui.the_repo().update("applications", app_id, data, actor="user")
    return ui.done(f"Application #{row['id']} saved.", url_for("ui.pipeline") + f"#app-{row['id']}")
