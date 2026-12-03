"""The wage lens and the gate badge: what a posting is worth in lottery entries, and whether it passed the gate.

Pure helpers over `Repo.wage()`. A posting location looks like "City, State, USA"; the wage table names areas like
"Dallas-Fort Worth-Arlington, TX", so a city is matched to an area by name plus the state, with a small alias table
for worksites that sit in a different metro area than their city name.
"""
from __future__ import annotations

from .campaign import ENTRIES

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

# (city, ST) -> a substring of the wage table's area_name, for worksites outside a named metro.
AREA_ALIASES = {
    ("Herndon", "VA"): "Washington-Arlington-Alexandria",
    ("Hawthorne", "CA"): "Los Angeles-Long Beach-Anaheim",
    ("New Carlisle", "IN"): "South Bend-Mishawaka",
    ("Jeffersonville", "OH"): "Southern Ohio nonmetropolitan",
    ("Culpeper", "VA"): "Washington-Arlington-Alexandria",
    ("Hermiston", "OR"): "Eastern Oregon nonmetropolitan",
    ("Avondale", "AZ"): "Phoenix-Mesa-Chandler",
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


def _area_for(repo, city, state, soc):
    alias = AREA_ALIASES.get((city, state))
    if alias:
        rows = repo.wage(soc, alias)
    else:
        rows = [r for r in repo.wage(soc, city)
                if f", {state}" in (r["area_name"] or "") or f"-{state}" in (r["area_name"] or "")]
    return rows[0] if len(rows) == 1 else None


def wage_line(repo, location: str | None, soc: str | None) -> dict | None:
    """The wage row for a posting's worksite, or None when the area cannot be told apart (Remote, unknown, ambiguous)."""
    if not soc:
        return None
    parsed = _city_state(location)
    if not parsed:
        return None
    row = _area_for(repo, parsed[0], parsed[1], soc)
    if not row or row["level3"] is None or row["level4"] is None:
        return None
    return {"area": row["area_name"], "soc": soc, "l3": row["level3"], "l4": row["level4"]}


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


def annotate(repo, rows: list[dict], default_soc: str | None = None) -> list[dict]:
    """Copies of the posting rows with `wl` (wage line or None), `entries` (L4 weight) and `gate`. A posting with
    no job code of its own uses `default_soc` (the user's, from settings)."""
    cache: dict = {}
    out = []
    for p in rows:
        key = (p.get("location"), p.get("soc") or default_soc)
        if key not in cache:
            cache[key] = wage_line(repo, *key)
        out.append({**p, "wl": cache[key], "entries": ENTRIES["IV"], "gate": gate(p, p.get("employer_verdict"))})
    return out


def sort_key(p: dict):
    """Found first, then fit high to low (unscored last), then the L4 wage high to low."""
    return (p["status"] != "found", -(p["fit"] or 0), -(p["wl"]["l4"] if p["wl"] else 0))
