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
KEYS = ("owner", "goal", "route", "milestones", "weekly_target", "pace_start", "tracks", "default_soc")


class MissingSettings(FileNotFoundError):
    def __init__(self, path: Path):
        self.path = Path(path)
        super().__init__(f"{self.path.name} not found at {self.path}. Open Claude Code in the kit folder and run "
                         f"/setup to create it.")


class Milestone(NamedTuple):
    label: str
    date: dt.date
    kind: Literal["start", "gate", "registration", "later"]
    note: str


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
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    missing = [k for k in KEYS if k not in raw]
    if missing:
        raise ValueError(f"settings.yaml is missing: {', '.join(missing)}. Run /setup to fill it in.")
    if raw["route"] not in ROUTES:
        raise ValueError(f"settings.yaml: route must be one of {', '.join(ROUTES)}, got {raw['route']!r}")
    target = raw["weekly_target"] or {}
    return Person(
        owner=str(raw["owner"]),
        goal=str(raw["goal"]),
        route=raw["route"],
        milestones=tuple(_milestone(m, i) for i, m in enumerate(raw["milestones"] or [])),
        weekly_target={"applications": int(target.get("applications", 0)), "outreach": int(target.get("outreach", 0))},
        pace_start=_date(raw["pace_start"], "pace_start"),
        tracks={int(t["id"]): str(t["name"]) for t in raw["tracks"] or []},
        default_soc=str(raw["default_soc"]),
    )
