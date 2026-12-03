"""The person a kit install belongs to, loaded from me/settings.yaml (written by /setup).

Every value that differs from one user to the next (name, goal, visa route, dates, weekly targets, role tracks,
default job code) comes from here. The engine never hard-codes them.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, NamedTuple

import yaml

import paths

ROUTES = ("cap_subject", "cap_exempt", "both")
MILESTONE_KINDS = ("start", "gate", "registration", "later")
OUTBOUND = ("ask", "resume_only")
KEYS = ("owner", "goal", "route", "milestones", "weekly_target", "pace_start", "tracks", "default_soc")


class MissingSettings(FileNotFoundError):
    def __init__(self, path: Path):
        self.path = Path(path)
        super().__init__(f"{self.path.name} not found at {self.path}. Open Claude Code in the kit folder and run "
                         f"/setup to create it.")


class SettingsError(ValueError):
    """settings.yaml exists but cannot be used (bad YAML, wrong shape, a bad value). The message names the file."""

    def __init__(self, path: Path, problem: str):
        self.path = Path(path)
        super().__init__(f"{self.path.name} at {self.path}: {problem}. Fix the file, or run /setup to rewrite it.")


class Milestone(NamedTuple):
    label: str
    date: dt.date
    kind: Literal["start", "gate", "registration", "later"]
    note: str


class Search(NamedTuple):
    sector: str
    locations: tuple[str, ...]
    remote: bool
    pay_floor: int | None


@dataclass(frozen=True)
class Person:
    owner: str
    goal: str
    route: Literal["cap_subject", "cap_exempt", "both"]
    milestones: tuple[Milestone, ...]
    weekly_target: dict[str, int] = field(hash=False)
    pace_start: dt.date
    tracks: dict[int, str] = field(hash=False)
    default_soc: str
    outbound: Literal["ask", "resume_only"] = "ask"
    search: Search | None = None
    cap_counted: bool = False  # already counted against the H-1B cap: a new employer files without the lottery


def _date(value, where: str) -> dt.date:
    if isinstance(value, dt.date):
        return value
    try:
        return dt.date.fromisoformat(str(value))
    except ValueError:
        raise ValueError(f"settings.yaml: {where} must be a date like 2031-03-01, got {value!r}") from None


def _milestone(raw: dict, i: int) -> Milestone:
    kind = raw.get("kind")
    if kind not in MILESTONE_KINDS:
        raise ValueError(f"settings.yaml: milestones[{i}].kind must be one of {', '.join(MILESTONE_KINDS)}, "
                         f"got {kind!r}")
    return Milestone(str(raw.get("label") or ""), _date(raw.get("date"), f"milestones[{i}].date"), kind,
                     str(raw.get("note") or ""))


def load(path: Path | None = None) -> Person:
    path = Path(path) if path else paths.settings()
    if not path.is_file():
        raise MissingSettings(path)
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as e:
        raise SettingsError(path, f"not valid YAML ({str(e).splitlines()[0]})") from None
    if not isinstance(raw, dict):
        raise SettingsError(path, "expected keys such as owner, goal and route, not a list or a single value")
    try:
        return _parse(raw)
    except SettingsError:
        raise
    except (ValueError, TypeError, KeyError, AttributeError) as e:
        raise SettingsError(path, str(e).removeprefix("settings.yaml: ") or type(e).__name__) from None


def _tracks(raw) -> dict[int, str]:
    if not isinstance(raw or [], list):
        raise ValueError("tracks must be a list of {id, name} entries")
    return {int(t["id"]): str(t["name"]) for t in raw or []}


def _search(raw) -> Search | None:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ValueError("search must have sector, locations, remote and pay_floor")
    locations = raw.get("locations") or []
    if not isinstance(locations, list):
        raise ValueError("search.locations must be a list of places")
    floor = raw.get("pay_floor")
    if floor is not None and (isinstance(floor, bool) or not isinstance(floor, int)):
        raise ValueError(f"search.pay_floor must be a whole number or empty, got {floor!r}")
    return Search(str(raw.get("sector") or ""), tuple(str(x) for x in locations), bool(raw.get("remote")), floor)


def _parse(raw: dict) -> Person:
    missing = [k for k in KEYS if k not in raw]
    if missing:
        raise ValueError(f"settings.yaml is missing: {', '.join(missing)}. Run /setup to fill it in.")
    if raw["route"] not in ROUTES:
        raise ValueError(f"settings.yaml: route must be one of {', '.join(ROUTES)}, got {raw['route']!r}")
    target = raw["weekly_target"] or {}
    if not isinstance(target, dict):
        raise ValueError("weekly_target must have applications and outreach numbers")
    outbound = raw.get("outbound", "ask")
    if outbound not in OUTBOUND:
        raise ValueError(f"outbound must be one of {', '.join(OUTBOUND)}, got {outbound!r}")
    cap_counted = raw.get("cap_counted", False)
    if not isinstance(cap_counted, bool):
        raise ValueError(f"cap_counted must be true or false, got {cap_counted!r}")
    return Person(
        owner=str(raw["owner"]),
        goal=str(raw["goal"]),
        route=raw["route"],
        milestones=tuple(_milestone(m, i) for i, m in enumerate(raw["milestones"] or [])),
        weekly_target={"applications": int(target.get("applications", 0)), "outreach": int(target.get("outreach", 0))},
        pace_start=_date(raw["pace_start"], "pace_start"),
        tracks=_tracks(raw["tracks"]),
        default_soc=str(raw["default_soc"]),
        outbound=outbound,
        search=_search(raw.get("search")),
        cap_counted=cap_counted,
    )
