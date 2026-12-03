"""The settings sections: `visa` (route and runway milestones) and `targets` (tracks, weekly targets, goal,
search, job sources). Both edit me/settings.yaml and keep every key they do not own."""
from __future__ import annotations

import datetime as dt

import pack
import person
from kitsetup.answers import as_date
from kitsetup.state import Staged

SETTINGS = "settings.yaml"
SOURCES = "sources.yaml"
CHECK_IN_DAYS = 56
VISA_KEYS = ("status", "authorization_end", "cap_counted", "route", "start")
TARGET_KEYS = ("sector", "tracks", "locations", "remote", "pay_floor", "weekly_target", "goal", "sources")
DEFAULT_WEEKLY = {"applications": 5, "outreach": 3}


def _march_first_after(day: dt.date) -> dt.date:
    year = day.year if day < dt.date(day.year, 3, 1) else day.year + 1
    return dt.date(year, 3, 1)


def milestones_for(start: dt.date, route: str, cap_counted: bool, authorization_end: dt.date | None,
                   status: str) -> tuple[list[dict], list[str]]:
    """The runway as settings.yaml milestones, sorted by date, and warnings about it."""
    items = [{"label": "Search starts", "date": start, "kind": "start", "note": ""},
             {"label": "Search check-in", "date": start + dt.timedelta(days=CHECK_IN_DAYS), "kind": "gate",
              "note": "keep going or change course"}]
    warnings = []
    if cap_counted:
        warnings.append("Already counted against the H-1B cap: a new employer can file without the lottery. "
                        "Confirm with an immigration attorney.")
    if route != "cap_exempt" and not cap_counted:
        first = _march_first_after(start)
        second = dt.date(first.year + 1, 3, 1)
        items.append({"label": "H-1B registration", "date": first, "kind": "registration",
                      "note": "estimated: USCIS announces the window each year"})
        if authorization_end is None or authorization_end >= second:
            items.append({"label": "Second registration", "date": second, "kind": "later",
                          "note": "if not selected the first time"})
        if authorization_end is not None and authorization_end < first:
            warnings.append(f"Work authorization ({status}) ends {authorization_end.isoformat()}, before the next "
                            f"H-1B registration ({first.isoformat()}). Talk to your DSO or an immigration "
                            f"attorney before relying on the lottery.")
    if authorization_end is not None:
        items.append({"label": "Work authorization ends", "date": authorization_end, "kind": "gate",
                      "note": f"{status} ends"})
    return sorted(items, key=lambda m: m["date"]), warnings


def default_goal(route: str, registration: dt.date | None, sector: str, cap_counted: bool = False) -> str:
    year = f" in {registration.year}" if registration else ""
    if route == "cap_exempt":
        return f"An H-1B with a cap-exempt {sector} employer."
    if cap_counted:
        return (f"An H-1B petition from a new sponsoring {sector} employer, without the registration (already "
                f"counted against the cap; confirm with an immigration attorney).")
    if route == "both":
        return f"H-1B registration{year}, or a cap-exempt {sector} employer."
    return f"H-1B registration{year} with a sponsoring {sector} employer."


def _mapping(section, name: str, allowed: tuple, problems: list[str]) -> bool:
    if not isinstance(section, dict):
        problems.append(f"{name}: expected a mapping, got {type(section).__name__}")
        return False
    bad = [k for k in section if k not in allowed]
    for key in bad:
        problems.append(f"{name}.{key}: unknown key; known: {', '.join(allowed)}")
    return not bad


def _flag(value, where: str, problems: list[str], default: bool = False) -> bool:
    if value is None:
        return default
    if not isinstance(value, bool):
        problems.append(f"{where}: expected true or false")
        return default
    return value


def stage_visa(section: dict, st: Staged, problems: list[str]) -> None:
    n = len(problems)
    if not _mapping(section, "visa", VISA_KEYS, problems):
        return
    status = section.get("status")
    if not isinstance(status, str) or not status.strip():
        problems.append("visa.status: expected text, such as the permit you hold")
    route = section.get("route")
    if route not in person.ROUTES:
        problems.append(f"visa.route: must be one of: {', '.join(person.ROUTES)}")
    cap_counted = _flag(section.get("cap_counted"), "visa.cap_counted", problems)
    end = None
    if section.get("authorization_end") is not None:
        end = as_date(section["authorization_end"], "visa.authorization_end", problems)
    start = dt.date.today()
    if section.get("start") is not None:
        start = as_date(section["start"], "visa.start", problems) or start
    if len(problems) > n:
        return
    items, warnings = milestones_for(start, route, cap_counted, end, status.strip())
    st.update_yaml(SETTINGS, {"route": route, "cap_counted": cap_counted, "milestones": items})
    st.warnings.extend(warnings)


def _int(value, where: str, problems: list[str]) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        problems.append(f"{where}: expected a whole number, 0 or more")
        return None
    return value


def _tracks(value, problems: list[str]) -> list[dict]:
    names = value
    if not isinstance(names, list) or not names or not all(isinstance(t, str) and t.strip() for t in names):
        problems.append("targets.tracks: expected a list of one or more track names")
        return []
    return [{"id": i + 1, "name": t.strip()} for i, t in enumerate(names)]


def _weekly(value, problems: list[str]) -> dict:
    if value is None:
        return dict(DEFAULT_WEEKLY)
    if not isinstance(value, dict):
        problems.append("targets.weekly_target: expected applications and outreach numbers")
        return {}
    out = {}
    for key in ("applications", "outreach"):
        got = _int(value.get(key, DEFAULT_WEEKLY[key]), f"targets.weekly_target.{key}", problems)
        if got is not None:
            out[key] = got
    for key in value:
        if key not in DEFAULT_WEEKLY:
            problems.append(f"targets.weekly_target.{key}: unknown key; known: applications, outreach")
    return out


def _sources(value, problems: list[str]) -> list[dict]:
    if value is None:
        return []
    if not isinstance(value, list):
        problems.append("targets.sources: expected a list")
        return []
    for i, entry in enumerate(value):
        where = f"targets.sources[{i}]"
        if not isinstance(entry, dict):
            problems.append(f"{where}: expected a mapping with employer and kind")
            continue
        employer = entry.get("employer")
        if not isinstance(employer, str) or not employer.strip():
            problems.append(f"{where}.employer: expected the employer's name")
        kind = entry.get("kind")
        if kind not in pack.FEED_KINDS:
            problems.append(f"{where}.kind: must be one of: {', '.join(pack.FEED_KINDS)}")
        elif kind == "rss":
            url = entry.get("url")
            if not isinstance(url, str) or not url.startswith(("http://", "https://")):
                problems.append(f"{where}.url: an rss source needs an http:// or https:// url")
    return list(value)


def stage_targets(section: dict, st: Staged, problems: list[str]) -> None:
    n = len(problems)
    if not _mapping(section, "targets", TARGET_KEYS, problems):
        return
    sector = section.get("sector")
    if sector not in pack.SECTORS:
        problems.append(f"targets.sector: must be one of: {', '.join(pack.SECTORS)}")
    tracks = _tracks(section.get("tracks"), problems)
    locations = section.get("locations") or []
    if not isinstance(locations, list) or not all(isinstance(x, str) for x in locations):
        problems.append("targets.locations: expected a list of places")
    remote = _flag(section.get("remote"), "targets.remote", problems)
    pay_floor = section.get("pay_floor")
    if pay_floor is not None:
        pay_floor = _int(pay_floor, "targets.pay_floor", problems)
    weekly = _weekly(section.get("weekly_target"), problems)
    goal = section.get("goal")
    if goal is not None and (not isinstance(goal, str) or not goal.strip()):
        problems.append("targets.goal: expected text or null")
    sources = _sources(section.get("sources"), problems)
    if len(problems) > n:
        return
    settings = st.read_yaml(SETTINGS)
    milestones = settings.get("milestones") or []
    start = next((m["date"] for m in milestones if m.get("kind") == "start"), None)
    registration = next((m["date"] for m in milestones if m.get("kind") == "registration"), None)
    route = settings.get("route")
    if not goal:
        goal = default_goal(route if route in person.ROUTES else "cap_subject", registration, sector,
                            settings.get("cap_counted") is True)
    st.update_yaml(SETTINGS, {
        "tracks": tracks, "weekly_target": weekly, "pace_start": start or dt.date.today(), "goal": goal.strip(),
        "search": {"sector": sector, "locations": list(locations), "remote": remote, "pay_floor": pay_floor}})
    st.write_yaml(SOURCES, {"sources": sources})
    st.tracks = {t["id"]: t["name"] for t in tracks}
