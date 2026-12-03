"""Are the hand-downloaded DOL files in place and loaded? Read-only: nothing is created or fetched."""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Optional

from deps import Check
from pack import Pack
import discover
import wages_load

LCA_URL = "https://www.dol.gov/agencies/eta/foreign-labor/performance"
OFLC_URL = "https://flag.dol.gov/wage-data/wage-data-downloads"
LOAD_FIX = "python3 engine/ct.py wages-load"
INIT_FIX = f"python3 engine/ct.py init, then {LOAD_FIX}"


def _lca(home: Path) -> Check:
    folder = home / "data" / "lca"
    files = discover.lca_files(folder)
    if files:
        return Check("lca", True, f"{len(files)} file(s): " + ", ".join(p.name for p in files), "")
    return Check("lca", False, f"no .xlsx files in {folder}",
                 f"Download the LCA disclosure data files (.xlsx) for the last two fiscal years from {LCA_URL} "
                 f"and save them in {folder}")


def _oflc(home: Path, pk: Pack) -> Check:
    folder = home / "data" / "oflc"
    wage_file = wages_load.SOURCE_FILES[pk.wage_source]
    missing = [n for n in (wage_file, wages_load.GEO) if not (folder / n).is_file()]
    if not missing:
        return Check("oflc", True, f"{wage_file} and {wages_load.GEO} in {folder}", "")
    return Check("oflc", False, f"missing in {folder}: {', '.join(missing)}",
                 f"Download the OFLC wage data from {OFLC_URL}, unzip it, and put {wage_file} and "
                 f"{wages_load.GEO} in {folder}")


def _wages(home: Path, pk: Pack) -> Check:
    db = home / "tracker.db"
    if not db.is_file():
        return Check("wages", False, f"{db} not found", INIT_FIX)
    socs = sorted({s[:7] for s in pk.socs})
    try:
        con = sqlite3.connect(f"{db.as_uri()}?mode=ro", uri=True)
        try:
            have = {r[0] for r in con.execute("SELECT DISTINCT soc FROM wages")}
        finally:
            con.close()
    except sqlite3.Error:
        return Check("wages", False, "wages table not readable", INIT_FIX)
    absent = [s for s in socs if s not in have]
    if absent:
        return Check("wages", False, "no wage rows for " + ", ".join(absent), LOAD_FIX)
    return Check("wages", True, "wage rows for " + ", ".join(socs), "")


def check(home: Path, pk: Optional[Pack]) -> list:
    home = Path(home)
    if pk is None:
        return [Check("pack", False, "pack.yaml missing or invalid", "/setup pack"), _lca(home)]
    return [Check("pack", True, "pack.yaml valid", ""), _lca(home), _oflc(home, pk), _wages(home, pk)]
