"""The wage lens and the gate badge: what a posting is worth in lottery entries, and whether it passed the gate.

Pure helpers over `Repo.wage()`. A posting location looks like "City, State, USA"; the wage table names areas like
"Dallas-Fort Worth-Arlington, TX", so a city is matched to an area by name plus the state, with a small alias table
for worksites that sit in a different metro area than their city name. The aliases come from the pack
(`area_aliases`); none are built in.
"""
from __future__ import annotations

from dataclasses import dataclass

from .campaign import ENTRIES


@dataclass(frozen=True)
class Lens:
    """What the wage lens shows: the user's default job code, the wage levels to show (the pack's accept_levels,
    or all four with no pack) and the pack's city -> area aliases."""
    default_soc: str
    levels: tuple[str, ...]
    aliases: dict


_ORDER = ("I", "II", "III", "IV")


def _lowest(levels) -> str:
    return min(levels, key=_ORDER.index)

STATES = {
    "Alabama": "AL", "Alaska": "AK", "Arizona": "AZ", "Arkansas": "AR", "California": "CA", "Colorado": "CO",
    "Connecticut": "CT", "Delaware": "DE", "District of Columbia": "DC", "Florida": "FL", "Georgia": "GA",
    "Hawaii": "HI", "Idaho": "ID", "Illinois": "IL", "Indiana": "IN", "Iowa": "IA", "Kansas": "KS",
    "Kentucky": "KY", "Louisiana": "LA", "Maine": "ME", "Maryland": "MD", "Massachusetts": "MA",
    "Michigan": "MI", "Minnesota": "MN", "Mississippi": "MS", "Missouri": "MO", "Montana": "MT",
    "Nebraska": "NE", "Nevada": "NV", "New Hampshire": "NH", "New Jersey": "NJ", "New Mexico": "NM",
    "New York": "NY", "North Carolina": "NC", "North Dakota": "ND", "Ohio": "OH", "Oklahoma": "OK",
    "Oregon": "OR", "Pennsylvania": "PA", "Rhode Island": "RI", "South Carolina": "SC", "South Dakota": "SD",
    "Tennessee": "TN", "Texas": "TX", "Utah": "UT", "Vermont": "VT", "Virginia": "VA", "Washington": "WA",
    "West Virginia": "WV", "Wisconsin": "WI", "Wyoming": "WY",
}

GATE_LABELS = {"sponsors": "Sponsors", "gate_fail": "Gate fail", "unscreened": "Unscreened", "avoid": "Avoid"}


def money(amount: int) -> str:
    """158350 -> "$158.4K" (rounded half up in whole tenths of a thousand, no float rounding surprises)."""
    tenths = (int(amount) + 50) // 100
    return f"${tenths // 10}.{tenths % 10}K"


def _city_state(location):
    parts = [p.strip() for p in (location or "").split(",")]
    if len(parts) < 2 or not parts[0]:
        return None
    state = STATES.get(parts[1]) or (parts[1].upper() if parts[1].upper() in STATES.values() else None)
    return (parts[0], state) if state else None


def _area_for(repo, city, state, soc, aliases):
    alias = aliases.get((city, state))
    if alias:
        rows = repo.wage(soc, alias)
    else:
        rows = [r for r in repo.wage(soc, city)
                if f", {state}" in (r["area_name"] or "") or f"-{state}" in (r["area_name"] or "")]
    return rows[0] if len(rows) == 1 else None


def wage_line(repo, location: str | None, soc: str | None, lens: Lens) -> dict | None:
    """The wage row for a posting's worksite at the lens levels (highest first), or None when the area cannot be
    told apart (Remote, unknown, ambiguous) or any requested level is blank."""
    if not soc:
        return None
    parsed = _city_state(location)
    if not parsed:
        return None
    row = _area_for(repo, parsed[0], parsed[1], soc, lens.aliases)
    if not row:
        return None
    levels = [(lv, row[f"level{_ORDER.index(lv) + 1}"]) for lv in sorted(lens.levels, key=_ORDER.index, reverse=True)]
    if not levels or any(amount is None for _, amount in levels):
        return None
    return {"area": row["area_name"], "soc": soc, "levels": levels}


def gate(posting: dict, employer_verdict: str | None) -> str:
    """sponsors, gate_fail, unscreened or avoid. A recorded gate failure in the notes outranks the employer verdict."""
    if "SKIP (gate)" in (posting.get("notes") or ""):
        return "gate_fail"
    verdict = (employer_verdict or "").upper()
    if verdict == "AVOID":
        return "avoid"
    if verdict in ("SPONSORS", "LIKELY"):
        return "sponsors"
    return "unscreened"


def annotate(repo, rows: list[dict], lens: Lens) -> list[dict]:
    """Copies of the posting rows with `wl` (wage line or None), `entries` (lottery weight of the lowest lens
    level) and `gate`. A posting with no job code of its own uses `lens.default_soc`."""
    cache: dict = {}
    entries = ENTRIES[_lowest(lens.levels)]
    out = []
    for p in rows:
        key = (p.get("location"), p.get("soc") or lens.default_soc)
        if key not in cache:
            cache[key] = wage_line(repo, *key, lens)
        out.append({**p, "wl": cache[key], "entries": entries, "gate": gate(p, p.get("employer_verdict"))})
    return out


def sort_key(p: dict):
    """Found first, then fit high to low (unscored last), then the highest lens level's wage high to low."""
    return (p["status"] != "found", -(p["fit"] or 0), -(p["wl"]["levels"][0][1] if p["wl"] else 0))
