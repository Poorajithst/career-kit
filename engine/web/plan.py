"""Plan: tasks by due date (overdue, this week, later, no date); mark done or reopen; add a task."""
from __future__ import annotations

import datetime as dt

from flask import render_template, request, url_for

from . import campaign, me, ui
from .pages import bp

ADD_FIELDS = ("title", "due", "track", "owner", "notes", "source")
SHOW = ("open", "done", "all")


def _group(tasks):
    """[(heading, rows)] in due order; empty groups dropped."""
    today = dt.date.today().isoformat()
    week = (dt.date.today() + dt.timedelta(days=7)).isoformat()
    groups = {"Overdue": [], "Next 7 days": [], "Later": [], "No due date": []}
    for t in sorted(tasks, key=lambda t: (t["due"] is None, t["due"] or "", t["id"])):
        open_ = t["status"] in ui.OPEN_TASK_STATUSES
        if t["due"] is None:
            groups["No due date"].append(t)
        elif t["due"] < today and open_:
            groups["Overdue"].append(t)
        elif t["due"] <= week:
            groups["Next 7 days"].append(t)
        else:
            groups["Later"].append(t)
    return [(h, rows) for h, rows in groups.items() if rows]


@bp.get("/plan")
def plan():
    show = request.args.get("show", "open")
    if show not in SHOW:
        show = "open"
    r = ui.the_repo()
    tasks = r.list("tasks")
    if show == "open":
        shown = [t for t in tasks if t["status"] in ui.OPEN_TASK_STATUSES]
    elif show == "done":
        shown = [t for t in tasks if t["status"] == "done"]
    else:
        shown = tasks
    tracks = sorted({t["track"] for t in tasks if t["track"]})
    owners = sorted({t["owner"] for t in tasks if t["owner"]} | {me.get().owner, "Claude"})
    counts = {s: sum(1 for t in tasks if t["status"] == s) for s in r.meta("tasks")["enums"]["status"]}
    return render_template("plan.html", title="Plan", active="plan", groups=_group(shown), show=show,
                           tracks=tracks, owners=owners, counts=counts, total=len(tasks))


@bp.post("/plan")
def add_task():
    row = ui.the_repo().create("tasks", ui.pick(ADD_FIELDS))
    return ui.done(f"Task added: {row['title']}.", url_for("ui.plan") + f"#task-{row['id']}")


@bp.post("/plan/<int:task_id>/status")
def task_status(task_id):
    status = request.form.get("status", "done")
    row = ui.the_repo().update("tasks", task_id, {"status": status})
    fragment = "_due_item.html" if request.form.get("view") == "today" else "_task_row.html"
    item = campaign.due_item({"kind": "task", "id": row["id"], "date": row["due"], "item": row["title"],
                              "owner": row["owner"]}, dt.date.today(), me.get().owner)
    item["closed"] = row["status"] not in ui.OPEN_TASK_STATUSES
    return ui.done(f"{row['title']}: {ui.label(row['status']).lower()}.", url_for("ui.plan"), fragment,
                   t=row, item=item, view=request.form.get("view", ""))
