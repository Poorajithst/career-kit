"""Read the DOL OFLC wage files for the pack's job codes. Standard library only.

ALC_Export.csv (or EDC_Export.csv, the ACWIA wages, with the same columns) has one row per (area, job code) with hourly wages for levels 1-4; Geography.csv names the areas.
Annual wage = hourly x 2080, rounded.
"""
from __future__ import annotations

import csv
from collections.abc import Sequence
from pathlib import Path

ALC, EDC, GEO = "ALC_Export.csv", "EDC_Export.csv", "Geography.csv"
SOURCE_FILES = {"alc": ALC, "acwia": EDC}
HOURS = 2080
LEVEL_COLS = ("Level1", "Level2", "Level3", "Level4")


def _norm(name: str) -> str:
    return name.strip().lstrip("﻿").lower().replace(" ", "").replace("_", "")


def _read(path: Path, needed: Sequence[str]):
    with path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        header = next(reader, [])
        index = {_norm(h): i for i, h in enumerate(header)}
        missing = [c for c in needed if _norm(c) not in index]
        if missing:
            raise ValueError(f"{path.name}: expected columns {', '.join(needed)}; missing {', '.join(missing)}; "
                             f"found header: {', '.join(header)}")
        cols = [index[_norm(c)] for c in needed]
        for row in reader:
            if row:
                yield [row[i].strip() if i < len(row) else "" for i in cols]


def _annual(hourly: str) -> int | None:
    try:
        return round(float(hourly.replace(",", "")) * HOURS) if hourly else None
    except ValueError:
        return None


def read_oflc(folder: Path, socs: Sequence[str], source: str = "alc") -> list[tuple]:
    """(area, area_name, soc, level1..level4 annual) for rows of the given job codes; blank-everywhere rows skipped."""
    folder = Path(folder)
    wage_file = SOURCE_FILES[source]
    alc, geo = folder / wage_file, folder / GEO
    if not alc.is_file() or not geo.is_file():
        raise FileNotFoundError(f"need {wage_file} and {GEO} in {folder}")
    wanted = {s[:7] for s in socs}
    names: dict[str, str] = {}
    for area, name in _read(geo, ("Area", "AreaName")):
        names.setdefault(area, name)
    out = []
    for area, soc, *hourly in _read(alc, ("Area", "SocCode", *LEVEL_COLS)):
        soc = soc[:7]
        if soc not in wanted:
            continue
        levels = [_annual(h) for h in hourly]
        if all(v is None for v in levels):
            continue
        out.append((area, names.get(area, ""), soc, *levels))
    return out
