"""Overview: the greeting and goal, the runway to the user's next milestone with this week's pace, Finish and submit
(prefilled packets waiting for the user), the Tonight queue (up to five moves), where the pipeline stands, and (on the
lottery route) what each wage level is worth in the lottery."""
from __future__ import annotations

import datetime as dt

from flask import current_app, render_template

import repo

from . import campaign, me, ui, wagelens
from .pages import bp

DUE_DAYS = 7


def campaign_runway(r) -> tuple[dict, dict]:
    """(runway, pace) for today, from every application and interaction. Shared with the Pipeline page."""
    today = dt.date.today()
    p = me.get()
    rw = campaign.runway(today, r.list("applications"), r.list("interactions"), p.milestones, p.pace_start)
    return rw, campaign.pace(rw, today, p.weekly_target, p.pace_start)


def _with_lens(r, items: list[dict]) -> list[dict]:
    """Tonight's posting items get the wage line and gate badge, the same lens the Postings page uses."""
    rows = wagelens.annotate(r, [i["posting"] for i in items if i["kind"] == "posting"], me.get().default_soc)
    lens = {row["id"]: row for row in rows}
    return [{**i, "posting": lens[i["id"]]} if i["kind"] == "posting" else i for i in items]


@bp.get("/overview")
def overview():
    r = ui.the_repo()
    now = dt.datetime.now()
    rw, pace = campaign_runway(r)
    found = r.postings_view(status="found")
    in_flight = [p for s in campaign.IN_FLIGHT for p in r.postings_view(status=s)]
    p = me.get()
    due = r.due(DUE_DAYS, owner=p.owner)
    tonight = _with_lens(r, campaign.tonight(due, found + in_flight, today=now.date(), owner=p.owner))
    return render_template(
        "today.html", title="Overview", active="overview",
        owner=p.owner, goal=p.goal, hello=campaign.greeting(now), now=now,
        runway=rw, pace=pace, tonight=tonight, countdown=campaign.countdown(now.date(), p.milestones),
        more_due=len(due) - sum(1 for item in tonight if item["kind"] != "posting"),
        pipe=r.pipeline(), open_stages=repo.OPEN_STAGES, closed_stages=ui.CLOSED_STAGES,
        entries=campaign.ENTRIES,
        unscored=sum(1 for p in found if p["fit"] is None),
        shortlisted=sum(1 for p in found if p["fit"] is not None and p["fit"] >= 3),
        in_flight=len(in_flight), shown=sum(1 for item in tonight if item["kind"] == "posting"),
        finish=r.packets_view(status="prefilled"))
