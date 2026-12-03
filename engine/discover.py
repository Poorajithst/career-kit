"""Rank H-1B sponsors from DOL LCA disclosure files (in me/data/lca/).

The title, job-code and relevance filters below are still the original program-manager defaults; the profession
pack replaces them with the user's own field (Plan 2).

Usage (from the kit folder):
    python3 engine/discover.py                       # all xlsx in DATA_DIR, min 3 filings
    python3 engine/discover.py --min 5 --states <two-letter codes, comma-separated>
Outputs out/sponsor-discovery.csv (all employers) and out/sponsor-discovery.md (top 150).
Only employer-level counts leave the source files; contact names and emails are never read into outputs.
The first run caches the matching rows to DATA_DIR/pm_rows.csv; delete it to re-read the xlsx files.
"""
import csv
import re
import sqlite3
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

import paths  # noqa: E402

HERE = Path(__file__).resolve().parent
DATA_DIR = paths.data() / "lca"
COLS = ["CASE_STATUS", "VISA_CLASS", "JOB_TITLE", "SOC_CODE", "EMPLOYER_NAME", "NAICS_CODE", "NEW_EMPLOYMENT",
        "CHANGE_EMPLOYER", "SECONDARY_ENTITY", "H_1B_DEPENDENT", "WORKSITE_CITY", "WORKSITE_STATE", "PW_WAGE_LEVEL",
        "WAGE_RATE_OF_PAY_FROM", "WAGE_UNIT_OF_PAY"]
TITLE = re.compile(r"\b(program|project|programme)\s+manager\b|\btpm\b|\bprogram\s+(lead|director)\b"
                   r"|\bdelivery\s+manager\b", re.I)
SOC_PREFIXES = ("11-", "13-", "15-")
RELEVANT = re.compile(r"security|risk|infrastructure|data\s*cent|compliance|facilit|physical|network|cyber|"
                      r"resilien|governance|grc|workplace", re.I)
SUFFIXES = {"inc", "llc", "corp", "corporation", "co", "ltd", "lp", "llp", "plc", "the", "company", "incorporated", "na"}
BLANK_LEVEL_FLOOR = 130000   # a pay floor when the LCA has no wage level; the profession pack sets this (Plan 2)
UNIT = {"Year": 1, "Month": 12, "Bi-Weekly": 26, "Week": 52, "Hour": 2080}


def keep(r) -> bool:
    """Certified H-1B, PM-type title, management/business/IT SOC, Level III-IV, not a staffing placement."""
    return (r.get("CASE_STATUS") == "Certified" and r.get("VISA_CLASS") == "H-1B"
            and bool(TITLE.search(r.get("JOB_TITLE") or ""))
            and str(r.get("SOC_CODE") or "").startswith(SOC_PREFIXES)
            and level_ok(r)
            and r.get("SECONDARY_ENTITY") != "Yes" and r.get("H_1B_DEPENDENT") != "Yes")


def level_ok(r) -> bool:
    """Level III/IV; or no OES level (private wage survey, common at big employers) with pay >= BLANK_LEVEL_FLOOR."""
    level = r.get("PW_WAGE_LEVEL")
    if level in ("III", "IV"):
        return True
    if level in (None, ""):
        pay = annual(r.get("WAGE_RATE_OF_PAY_FROM"), r.get("WAGE_UNIT_OF_PAY"))
        return bool(pay and pay >= BLANK_LEVEL_FLOOR)
    return False


def norm(name) -> str:
    words = re.sub(r"[^a-z0-9]+", " ", (name or "").lower()).split()
    return " ".join(w for w in words if w not in SUFFIXES)


def annual(value, unit):
    try:
        return round(float(value) * UNIT.get(unit, 1)) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _num(v):
    try:
        return int(float(v or 0))
    except (TypeError, ValueError):
        return 0


def rank(rows, min_filings=1):
    groups = defaultdict(list)
    for r in rows:
        groups[norm(r["EMPLOYER_NAME"])].append(r)
    out = []
    for key, rs in groups.items():
        if len(rs) < min_filings:
            continue
        wages = [w for w in (annual(r.get("WAGE_RATE_OF_PAY_FROM"), r.get("WAGE_UNIT_OF_PAY")) for r in rs) if w]
        sites = Counter(f"{(r.get('WORKSITE_CITY') or '').title()}, {r.get('WORKSITE_STATE') or ''}" for r in rs)
        titles = Counter((r.get("JOB_TITLE") or "").strip() for r in rs)
        out.append({
            "employer": Counter(r["EMPLOYER_NAME"] for r in rs).most_common(1)[0][0],
            "key": key,
            "filings": len(rs),
            "new_hires": sum(1 for r in rs if _num(r.get("NEW_EMPLOYMENT")) > 0),
            "level4": sum(1 for r in rs if r.get("PW_WAGE_LEVEL") == "IV"),
            "security_relevant": sum(1 for r in rs if RELEVANT.search(r.get("JOB_TITLE") or "")),
            "median_wage": round(statistics.median(wages)) if wages else None,
            "naics": Counter(str(r.get("NAICS_CODE") or "") for r in rs).most_common(1)[0][0],
            "top_sites": "; ".join(f"{s} ({n})" for s, n in sites.most_common(3)),
            "sample_titles": " | ".join(t for t, _ in titles.most_common(3)),
        })
    return sorted(out, key=lambda e: (-e["filings"], -e["level4"], e["employer"]))


def read_xlsx(path):
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True)
    rows = wb.worksheets[0].iter_rows(values_only=True)
    idx = {h: i for i, h in enumerate(next(rows))}
    pick = [(c, idx[c]) for c in COLS]
    for vals in rows:
        yield {c: vals[i] for c, i in pick}
    wb.close()


def load(data_dir=DATA_DIR):
    cache = data_dir / "pm_rows.csv"
    if cache.exists():
        with cache.open(newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))
    kept = []
    for p in sorted(data_dir.glob("*.xlsx")):
        n0 = len(kept)
        kept.extend(r for r in read_xlsx(p) if keep(r))
        print(f"read {p.name}: kept {len(kept) - n0}", file=sys.stderr)
    with cache.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader()
        w.writerows(kept)
    return kept


def tracked_keys(db=None):
    con = sqlite3.connect(db or paths.db())
    try:
        return {norm(n): v for n, v in con.execute("SELECT name, verdict FROM employers")}
    finally:
        con.close()


def in_tracker(key, tracked):
    """Tracker name 'amazon' matches LCA 'amazon com services'; whole-word prefix match only."""
    for k, verdict in tracked.items():
        if k and (key == k or key.startswith(k + " ")):
            return verdict or "tracked"
    return ""


def main(argv):
    min_filings = int(argv[argv.index("--min") + 1]) if "--min" in argv else 3
    states = set(argv[argv.index("--states") + 1].upper().split(",")) if "--states" in argv else None
    rows = [r for r in load() if not states or (r.get("WORKSITE_STATE") or "").upper() in states]
    ranked = rank(rows, min_filings)
    tracked = tracked_keys()
    for e in ranked:
        e["in_tracker"] = in_tracker(e["key"], tracked)
    out = paths.out()
    with (out / "sponsor-discovery.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(ranked[0]) if ranked else ["employer"])
        w.writeheader()
        w.writerows(ranked)
    new = [e for e in ranked if not e["in_tracker"]]
    lines = [f"# Sponsor discovery (DOL LCA FY2026, certified H-1B, PM titles, Level III-IV, no staffing placements)",
             "", f"Filter: min {min_filings} filings" + (f"; worksite states {','.join(sorted(states))}" if states else "; US-wide"),
             f"Employers: {len(ranked)} total, {len(new)} not yet in the tracker.", "",
             "| # | Employer | Filings | New hires | L4 | Security-relevant | Median wage | Top sites | In tracker | Sample titles |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for i, e in enumerate(ranked[:150], 1):
        wage = f"${e['median_wage']:,}" if e["median_wage"] else ""
        lines.append(f"| {i} | {e['employer']} | {e['filings']} | {e['new_hires']} | {e['level4']} | "
                     f"{e['security_relevant']} | {wage} | {e['top_sites']} | {e['in_tracker']} | {e['sample_titles']} |")
    (out / "sponsor-discovery.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return f"{len(rows)} matching filings -> {len(ranked)} employers ({len(new)} new); wrote out/sponsor-discovery.md/.csv"


if __name__ == "__main__":
    print(main(sys.argv[1:]))
