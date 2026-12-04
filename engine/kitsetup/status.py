"""What setup has done so far: one row per section, read from me/ without creating anything."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import automation
import mira
import pack
import paths

REQUIRED = ("about", "contact", "visa", "targets", "pack", "forms", "mira", "automation", "tracker")
LINK_KEYS = ("linkedin", "portfolio", "github", "scholar", "orcid", "licenseLookup")


@dataclass(frozen=True)
class Row:
    section: str
    state: Literal["done", "missing", "optional"]
    detail: str


def _yaml(path: Path) -> dict:
    import yaml
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError):
        return {}
    return data if isinstance(data, dict) else {}


def _row(section: str, ok: bool, done: str, fix: str | None = None) -> Row:
    return Row(section, "done" if ok else "missing", done if ok else f"run /setup {fix or section}")


def _pack_row(home: Path) -> Row:
    try:
        pack.load(home / "pack.yaml", paths.sectors_dir())
    except pack.MissingPack:
        return Row("pack", "missing", "MissingPack: run /setup pack")
    except pack.PackError as e:
        return Row("pack", "missing", f"{len(e.problems)} problems: run /setup pack")
    return Row("pack", "done", "pack.yaml valid")


def _data_row(home: Path) -> Row:
    import datacheck
    try:
        pk = pack.load(home / "pack.yaml", paths.sectors_dir())
    except (pack.MissingPack, pack.PackError):
        pk = None
    rows = datacheck.check(home, pk)
    bad = [r.name for r in rows if not r.ok]
    if bad:
        return Row("data", "missing", f"{', '.join(bad)} missing: run: python3 engine/ct.py data check")
    return Row("data", "done", "DOL files in place and loaded")


def _mira_row(home: Path) -> Row:
    choice = _yaml(home / "settings.yaml").get("mira")
    if isinstance(choice, dict) and choice.get("install") is False:
        return Row("mira", "done", "not installed (the user's choice): /setup mira to install")
    if isinstance(choice, dict) and choice.get("install") is True:
        token = mira.read_token(home / ".autofill_token")
        when = mira.connected_at(home / "tracker.db", mira.token_fingerprint(token)) if token else None
        if when:
            return Row("mira", "done", f"connected {when}")
    return Row("mira", "missing", "run /setup mira")


def _automation_row(home: Path) -> Row:
    path = home / "settings.yaml"
    if automation.read_section(path) is None:
        return Row("automation", "missing", "run /setup automation")
    a = automation.load(path)
    if a.problem:
        return Row("automation", "missing", f"{a.problem}: run /setup automation")
    if a.auto_submit:
        return Row("automation", "done", f"auto-submit on, cap {a.daily_cap} a day; logins: {a.password_manager}")
    return Row("automation", "done", f"auto-submit off; logins: {a.password_manager}")


def status(home: Path) -> list[Row]:
    home = Path(home)
    profile, settings = _yaml(home / "profile.yaml"), _yaml(home / "settings.yaml")
    links = [k for k in LINK_KEYS if profile.get(k)]
    return [
        _row("about", (home / "content" / "master.yaml").is_file(), "content/master.yaml"),
        _row("contact", bool(profile.get("firstName") and profile.get("email")), "name and email set"),
        Row("links", "optional", ", ".join(links) if links else "none set"),
        _row("visa", bool(settings.get("route") and settings.get("milestones")), "route and milestones set"),
        _row("targets", bool(settings.get("tracks") and settings.get("pace_start")), "tracks and pace set"),
        _pack_row(home),
        _row("forms", bool(profile.get("standard")) and profile.get("approved") is True, "profile approved"),
        _mira_row(home),
        _automation_row(home),
        _data_row(home),
        _row("tracker", (home / "tracker.db").is_file(), "tracker.db"),
    ]


def render(rows: list[Row]) -> list[str]:
    return [f"{r.section:<8} {r.state:<8} {r.detail}" for r in rows]


def ok(rows: list[Row]) -> bool:
    return not any(r.state == "missing" for r in rows)
