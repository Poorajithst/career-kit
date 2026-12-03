"""The campaign itself, as data and pure functions (no Flask, no database).

The lottery weight of each wage level lives here, because it is law, not personal. Everything about the person
(owner, goal, milestones, weekly targets, pace start) comes from me/settings.yaml through person.load() and is
passed in by the caller. Today and Pipeline turn them into the runway, the pace line and the Tonight queue.
"""
from __future__ import annotations

import datetime as dt
from collections import Counter

# Weighted H-1B selection: a registration at wage level IV goes into the lottery four times, level I once.
ENTRIES = {"IV": 4, "III": 3, "II": 2, "I": 1}

OUTREACH_KINDS = frozenset({"message", "email", "call", "referral", "follow_up"})

# The runway is drawn to scale from the first week to the registration, which sits at TRACK_END. The stretch
# from there to 100 is a run-on to the fallback year, not to scale.
TRACK_END = 85.0

# Tonight shows at most this many shortlisted postings, so due tasks and follow-ups are never crowded out.
TONIGHT_POSTINGS = 3

_HREF = {"task": "/plan#task-{id}", "application": "/pipeline#app-{id}", "contact": "/people",
         "posting": "/postings/{id}"}
_KIND_WORD = {"task": "Task", "application": "Follow-up", "contact": "Contact"}
# Postings in Tonight: in-flight work first (ready, then tailoring), each named by its next action.
IN_FLIGHT = ("ready", "tailoring")
_POSTING_VERB = {"found": "Apply", "tailoring": "Build the resume", "ready": "Log the send"}


def monday(d: dt.date) -> dt.date:
    return d - dt.timedelta(days=d.weekday())


def _date(value):
    if isinstance(value, dt.date):
        return value
    try:
        return dt.date.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None


def _weekly(rows, column, keep=lambda row: True) -> Counter:
    """How many rows fall in each Monday-to-Sunday week, keyed by the week's Monday."""
    return Counter(monday(d) for row in rows if keep(row) and (d := _date(row.get(column))) is not None)


def _is_outreach(row) -> bool:
    return row.get("kind") in OUTREACH_KINDS and bool(row.get("contact_id"))


def runway(today: dt.date, applications: list[dict], interactions: list[dict], milestones, pace_start: dt.date) -> dict:
    """Week-by-week track from the current week (or the first week of the search, once it has begun) to the
    registration week, with applications and outreach counted per week, plus the milestone markers.
    x is a position from 0 to 100."""
    end, end_kind = runway_end(today, milestones)
    first = min(monday(today), monday(pace_start))
    last = max(monday(end), monday(today))
    span = max((end - first).days, 1)

    def x(day):
        return round(min(max((day - first).days / span, 0.0), 1.0) * TRACK_END, 2)

    apps = _weekly(applications, "applied")
    outreach = _weekly(interactions, "date", _is_outreach)
    this_week = monday(today)
    weeks = []
    start = first
    while start <= last:
        weeks.append({"start": start, "apps": apps[start], "outreach": outreach[start],
                      "past": start < this_week, "current": start == this_week, "x": x(start)})
        start += dt.timedelta(days=7)
    markers = [{"label": label, "date": day, "note": note, "kind": kind,
                "x": 100.0 if kind == "later" and end_kind != "later" else x(day)} for label, day, kind, note in milestones]
    markers.sort(key=lambda m: (m["x"], m["date"]))
    labels = {day: label for label, day, _, _ in milestones}
    return {"weeks": weeks, "markers": markers, "now": x(today), "end_kind": end_kind,
            "end_label": labels.get(end, "your next milestone")}


def runway_end(today: dt.date, milestones) -> tuple[dt.date, str]:
    """(date, kind) the runway is drawn to: the registration until it has passed, then the second attempt, so the
    weeks keep their spacing after the registration instead of piling up at the end of the track."""
    by_kind = {kind: day for _, day, kind, _ in milestones}
    if "registration" not in by_kind:   # no lottery registration (e.g. cap-exempt): run to the last milestone
        last = max((day for _, day, _, _ in milestones), default=today)
        return max(last, today), "registration"
    registration = by_kind["registration"]
    later = by_kind.get("later")
    if today > registration and later and later > registration:
        return later, "later"
    return registration, "registration"


def countdown(today: dt.date, milestones) -> str:
    """One line under the runway: days to the next gate or registration, e.g. '80 days to the 15 Feb gate'."""
    words = {"gate": "the {d} gate", "registration": "the {label} ({d}, estimated)", "later": "the second attempt ({d})"}
    ahead = sorted((day, kind, label) for label, day, kind, _ in milestones if kind in words and day >= today)
    if not ahead:
        return ""
    parts = []
    for day, kind, label in ahead[:2]:
        n = (day - today).days
        when = "Today: " if n == 0 else f"{n} day{'' if n == 1 else 's'} to "
        text = words[kind].format(d=f"{day.day} {day:%b}" + (f" {day.year}" if n > 300 else ""), label=label)
        parts.append(when + text)
    return " · ".join(parts)


def pace(rw: dict, today: dt.date, targets: dict, pace_start: dt.date) -> dict:
    """This week's counts against the weekly targets. `starts` is the pace start date while it is still ahead."""
    week = next((w for w in rw["weeks"] if w["current"]), {"apps": 0, "outreach": 0})
    starts = pace_start if today < pace_start else None
    return {"apps": week["apps"], "outreach": week["outreach"], "targets": targets, "starts": starts,
            "days_to_start": (pace_start - today).days if starts else None,
            # Saffron only once the week is live and still short of a target.
            "behind": starts is None and (week["apps"] < targets["applications"]
                                          or week["outreach"] < targets["outreach"])}


def when_text(day, today: dt.date) -> str:
    """'2 days overdue', 'Due today', 'Due tomorrow', 'Due 4 Dec'."""
    day = _date(day)
    if day is None:
        return "No due date"
    days = (day - today).days
    if days < 0:
        return f"{-days} day{'' if days == -1 else 's'} overdue"
    if days == 0:
        return "Due today"
    if days == 1:
        return "Due tomorrow"
    return f"Due {day.day} {day:%b}" + ("" if day.year == today.year else f" {day.year}")


def due_item(row: dict, today: dt.date, owner: str | None = None) -> dict:
    """One Repo.due() row (kind, id, date, item, owner) as a Tonight item. A task owned by someone other than
    `owner` (the user) names its owner."""
    kind = row["kind"]
    day = _date(row.get("date"))
    title = f"Follow up with {row['item']}" if kind == "contact" else row["item"]
    parts = [_KIND_WORD[kind]]
    if kind == "task" and row.get("owner") and row["owner"] != owner:
        parts.append(row["owner"])
    parts.append(when_text(day, today))
    return {"kind": kind, "id": row["id"], "title": title, "detail": " · ".join(parts),
            "href": _HREF[kind].format(id=row["id"]), "overdue": day is not None and day < today}


def _posting_item(p: dict) -> dict:
    parts = [p.get("employer") or "", p.get("location") or "Location not listed", f"fit {p['fit']}" if p.get("fit") else ""]
    level = p.get("wage_level")
    if level in ENTRIES:
        n = ENTRIES[level]
        parts.append(f"Level {level}, {n} entr{'y' if n == 1 else 'ies'}")
    status = p.get("status") or "found"
    return {"kind": "posting", "id": p["id"], "title": f"{_POSTING_VERB.get(status, 'Apply')}: {p['title']}",
            "detail": " · ".join(x for x in parts if x), "href": _HREF["posting"].format(id=p["id"]),
            "overdue": False, "status": status, "posting": p}


def _disambiguate(items: list[dict]) -> list[dict]:
    """Two postings with the same title (one role, two sites): add the city to each title."""
    seen = Counter(i["posting"]["title"] for i in items)
    out = []
    for i in items:
        city = (i["posting"].get("location") or "").split(",")[0].strip()
        out.append({**i, "title": f"{i['title']} ({city})"} if seen[i["posting"]["title"]] > 1 and city else i)
    return out


def tonight(due_rows: list[dict], postings: list[dict], limit=5, today: dt.date | None = None,
            owner: str | None = None) -> list[dict]:
    """Up to `limit` moves for tonight: overdue items, items due today, up to TONIGHT_POSTINGS postings, then other
    due items to fill the rest. Postings already in flight come first (ready: log the send; tailoring: build the
    resume), then shortlisted ones (fit 4+, status found; best fit, then most lottery entries where the wage level
    is known, then oldest)."""
    today = today or dt.date.today()
    overdue, due_today, later = [], [], []
    for row in sorted(due_rows, key=lambda r: (str(r.get("date") or ""), r["id"])):
        item = due_item(row, today, owner)
        day = _date(row.get("date"))
        (overdue if item["overdue"] else due_today if day == today else later).append(item)
    in_flight = sorted((p for p in postings if p.get("status") in IN_FLIGHT),
                       key=lambda p: (IN_FLIGHT.index(p["status"]), -(p.get("fit") or 0), p["id"]))
    picks = sorted((p for p in postings if p.get("status") == "found" and (p.get("fit") or 0) >= 4),
                   key=lambda p: (-p["fit"], -ENTRIES.get(p.get("wage_level"), 0), p["id"]))
    shortlist = _disambiguate([_posting_item(p) for p in (in_flight + picks)[:TONIGHT_POSTINGS]])
    return (overdue + due_today + shortlist + later)[:limit]


def greeting(now: dt.datetime) -> str:
    if now.hour < 12:
        return "Morning"
    if now.hour < 17:
        return "Afternoon"
    return "Evening"
