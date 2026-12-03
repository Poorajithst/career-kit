"""Log: the activity log (events) by local day: who did what, when. Read-only; ?days=1-90, default 7."""
from __future__ import annotations

import datetime as dt

from flask import render_template, request

from . import ui
from .pages import bp

DEFAULT_DAYS = 7
DAY_CHOICES = (7, 30, 90)


def _days() -> int:
    """?days= as a whole number 1-90; anything else falls back to 7."""
    raw = (request.args.get("days") or "").strip()
    return int(raw) if raw.isdigit() and 1 <= int(raw) <= 90 else DEFAULT_DAYS


@bp.get("/log")
def log():
    days = _days()
    groups = [(dt.date.fromisoformat(day), rows) for day, rows in ui.the_repo().events_by_day(days)]
    return render_template("log.html", title="Log", active="log", days=days, groups=groups, choices=DAY_CHOICES)
