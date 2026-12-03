"""Rank H-1B sponsors from DOL LCA disclosure files (in me/data/lca/), for the field named in me/pack.yaml.

The profession pack supplies the job codes, title words, relevance words and level rule. The route in me/settings.yaml
decides whether the cap-subject (lottery) list is shown. Employers that look cap-exempt (the tracker says so, or the
name or NAICS code points to a university) get their own list, without the level filter. That list holds signals
only; confirm with the employer: no label in it ("likely", "possibly") is a "yes", because only the employer or a
DSO/attorney can confirm cap exemption.

Usage (from the kit folder):
    python3 engine/discover.py                       # all xlsx in me/data/lca, min 3 filings
    python3 engine/discover.py --min 5 --states <two-letter codes, comma-separated>
Outputs me/out/sponsor-discovery.csv (all employers, column `list`) and me/out/sponsor-discovery.md (top 150 each).
Only employer-level counts leave the source files; contact names and emails are never read into outputs.
The first run caches the matching rows to me/data/lca/lca_rows-<hash>.csv, named by the pack's job codes and title
words and by the xlsx files present; change the pack or the files and a new cache is built. The xlsx files are
downloaded by hand; with none in me/data/lca, nothing is cached and the run stops with a message.
"""
import argparse
import csv
import hashlib
import json
import re
import sqlite3
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import NamedTuple

import pack as packmod
import paths
import person
from pack import LevelRule, Pack

COLS = ["CASE_STATUS", "VISA_CLASS", "JOB_TITLE", "SOC_CODE", "EMPLOYER_NAME", "NAICS_CODE", "NEW_EMPLOYMENT",
        "CHANGE_EMPLOYER", "SECONDARY_ENTITY", "H_1B_DEPENDENT", "WORKSITE_CITY", "WORKSITE_STATE", "PW_WAGE_LEVEL",
        "WAGE_RATE_OF_PAY_FROM", "WAGE_UNIT_OF_PAY"]
SUFFIXES = {"inc", "llc", "corp", "corporation", "co", "ltd", "lp", "llp", "plc", "the", "company", "incorporated", "na"}
UNIT = {"Year": 1, "Month": 12, "Bi-Weekly": 26, "Week": 52, "Hour": 2080}
TOP = 150
CAP_EXEMPT_NOTE = "signals only; confirm with the employer"
CAP_EXEMPT_HEADING = f"## Cap-exempt employers ({CAP_EXEMPT_NOTE})"
CAP_SUBJECT_HEADING = "## Cap-subject employers (lottery)"


def data_dir() -> Path:
    return paths.data() / "lca"


def keep(r: dict, pk: Pack) -> bool:
    """Certified H-1B, a title and job code from the pack, not a staffing placement. No level test here."""
    return (r.get("CASE_STATUS") == "Certified" and r.get("VISA_CLASS") == "H-1B"
            and pk.title_ok(r.get("JOB_TITLE") or "")
            and str(r.get("SOC_CODE") or "").startswith(pk.socs)
            and r.get("SECONDARY_ENTITY") != "Yes" and r.get("H_1B_DEPENDENT") != "Yes")


def level_ok(r: dict, rule: LevelRule) -> bool:
    """Level in the pack's accepted levels; or no OES level with annual pay at or above the pack's blank-level floor."""
    level = r.get("PW_WAGE_LEVEL")
    if level in rule.accept_levels:
        return True
    if level in (None, "") and rule.blank_level_floor is not None:
        pay = annual(r.get("WAGE_RATE_OF_PAY_FROM"), r.get("WAGE_UNIT_OF_PAY"))
        return bool(pay and pay >= rule.blank_level_floor)
    return False


def cap_exempt_signal(name: str, naics: str) -> tuple[str, bool]:
    """(label, strong): a hint that an employer may be cap-exempt. Never 'yes': the employer or a DSO/attorney has to
    confirm. Strong is the industry code; a name alone is weak, so the employer also stays on the cap-subject list."""
    if str(naics or "").startswith("6113"):
        return "likely: NAICS 6113 (colleges and universities)", True
    if {"university", "college"} & set(norm(name).split()):
        return "possibly: name says university or college; confirm", False
    return "", False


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


def rank(rows, pk: Pack, min_filings: int = 1) -> list[dict]:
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
            "relevant": sum(1 for r in rs if pk.relevance(r.get("JOB_TITLE") or "") > 0),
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


def lca_files(data_dir: Path) -> list[Path]:
    return sorted(data_dir.glob("*.xlsx"))


def cache_path(data_dir: Path, pk: Pack) -> Path:
    """Named by the pack's job codes and title words and by which xlsx files exist (name, size, mtime), so adding
    or replacing a file builds a new cache."""
    files = []
    for p in lca_files(data_dir):
        st = p.stat()
        files.append([p.name, st.st_size, st.st_mtime_ns])
    key = json.dumps({"socs": list(pk.socs), "titles_include": list(pk.titles_include),
                      "titles_exclude": list(pk.titles_exclude), "files": files}, sort_keys=True)
    return data_dir / f"lca_rows-{hashlib.sha256(key.encode('utf-8')).hexdigest()[:12]}.csv"


def load(data_dir: Path, pk: Pack) -> tuple[list[dict], str]:
    """The kept rows and a line saying where they came from. Exits with a message when there are no xlsx files."""
    files = lca_files(data_dir)
    if not files:
        where = "is empty" if data_dir.is_dir() else "does not exist"
        raise SystemExit(f"No LCA files found: {data_dir} {where}. Download the DOL LCA disclosure files (xlsx) by "
                         f"hand from the Department of Labor OFLC performance data page and put them in me/data/lca, "
                         f"then run discover again.")
    cache = cache_path(data_dir, pk)
    if cache.exists():
        with cache.open(newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f)), f"rows came from the cache {cache.name}; no xlsx file was read"
    kept = []
    for p in files:
        n0 = len(kept)
        kept.extend(r for r in read_xlsx(p) if keep(r, pk))
        print(f"read {p.name}: kept {len(kept) - n0}", file=sys.stderr)
    with cache.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader()
        w.writerows(kept)
    return kept, "LCA files read: " + ", ".join(p.name for p in files)


def tracked_keys(db=None) -> dict[str, tuple[str, str]]:
    """Normalised employer name -> (verdict, cap_exempt) from the tracker; empty when there is no tracker yet."""
    db = Path(db or paths.db())
    if not db.is_file():
        return {}
    con = sqlite3.connect(db)
    try:
        return {norm(n): (v or "", c or "") for n, v, c in
                con.execute("SELECT name, verdict, cap_exempt FROM employers")}
    except sqlite3.OperationalError:
        return {}
    finally:
        con.close()


def tracker_entry(key: str, tracked: dict) -> tuple[str, str] | None:
    """The tracker row for an LCA employer key, for the In tracker column only: whole-word prefix match
    ('amazon' matches 'amazon com services'), longest tracked name wins so the result does not depend on order."""
    best = max((k for k in tracked if k and (key == k or key.startswith(k + " "))), key=len, default=None)
    return tracked[best] if best is not None else None


class Result(NamedTuple):
    cap_subject: list
    cap_exempt: list
    omitted: int


def run(rows, pk: Pack, route: str, tracked: dict, min_filings: int = 3) -> Result:
    """Split the kept rows into a cap-exempt list (no level filter) and a cap-subject list (level rule applies)."""
    by_key = defaultdict(list)
    for r in rows:
        by_key[norm(r["EMPLOYER_NAME"])].append(r)
    labels, weak, tracker_verdict = {}, set(), {}
    for key, rs in by_key.items():
        near = tracker_entry(key, tracked)
        tracker_verdict[key] = (near[0] or "tracked") if near else ""
        entry = tracked.get(key)   # cap-exempt calls need an exact name match: 'Columbia' is not 'Columbia Sportswear'
        if entry and entry[1] in ("yes", "likely"):
            labels[key] = f"tracker: {entry[1]}"
        elif not (entry and entry[1] == "no"):
            sig, strong = cap_exempt_signal(rs[0]["EMPLOYER_NAME"], rs[0].get("NAICS_CODE"))
            if sig:
                labels[key] = sig
                if not strong:
                    weak.add(key)
    exempt_rows = [r for k, rs in by_key.items() if k in labels for r in rs]
    subject_rows = [r for k, rs in by_key.items() if k not in labels or k in weak for r in rs
                    if level_ok(r, pk.level_rule)]
    exempt, subject = rank(exempt_rows, pk, min_filings), rank(subject_rows, pk, min_filings)
    for e in exempt:
        e["cap_exempt"] = labels[e["key"]]
        e["in_tracker"] = tracker_verdict[e["key"]]
    for e in subject:
        e["cap_exempt"] = labels.get(e["key"], "") if e["key"] in weak else ""
        e["in_tracker"] = tracker_verdict[e["key"]]
    if route == "cap_exempt":
        return Result([], exempt, len(subject))
    return Result(subject, exempt, 0)


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="discover.py", description="Rank H-1B sponsors from DOL LCA disclosure files "
                                 "for the field in me/pack.yaml; cap-exempt employers are listed separately.")
    ap.add_argument("--min", type=int, default=3, metavar="N", dest="min_filings",
                    help="fewest filings an employer needs to be listed (default 3)")
    ap.add_argument("--states", metavar="AA,BB", help="keep only these worksite states (two-letter codes)")
    return ap


def _table(lines: list, entries: list) -> None:
    lines += ["| # | Employer | Filings | New hires | L4 | Relevant | Median wage | Top sites | In tracker | Cap-exempt "
              "| Sample titles |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for i, e in enumerate(entries[:TOP], 1):
        wage = f"${e['median_wage']:,}" if e["median_wage"] else ""
        lines.append(f"| {i} | {e['employer']} | {e['filings']} | {e['new_hires']} | {e['level4']} | {e['relevant']} | "
                     f"{wage} | {e['top_sites']} | {e['in_tracker']} | {e['cap_exempt']} | {e['sample_titles']} |")


def main(argv) -> str:
    ap = _parser()
    if "-h" in argv or "--help" in argv:
        return ap.format_help()
    args = ap.parse_args(argv)
    try:
        pk = packmod.load()
        route = person.load().route
    except (packmod.MissingPack, packmod.PackError, person.MissingSettings, person.SettingsError) as e:
        raise SystemExit(str(e)) from None
    states = {s.strip().upper() for s in args.states.split(",") if s.strip()} if args.states else None
    ddir = data_dir()
    loaded, source = load(ddir, pk)
    rows = [r for r in loaded if not states or (r.get("WORKSITE_STATE") or "").upper() in states]
    res = run(rows, pk, route, tracked_keys(), args.min_filings)
    listed = [dict(e, list="cap_exempt") for e in res.cap_exempt] + [dict(e, list="cap_subject") for e in res.cap_subject]
    out = paths.out()
    out.mkdir(parents=True, exist_ok=True)
    fields = ["list"] + [k for k in (listed[0] if listed else {"employer": 0}) if k != "list"]
    with (out / "sponsor-discovery.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(listed)
    levels = ", ".join(pk.level_rule.accept_levels)
    floor = pk.level_rule.blank_level_floor
    lines = [f"# Sponsor discovery: {pk.name}", "",
             f"Job codes: {', '.join(pk.socs)}. Title words: {', '.join(pk.titles_include)}. "
             f"Accepted wage levels: {levels} (cap-subject list only)"
             + (f"; blank level counts from ${floor:,} a year" if floor is not None else "") + ".",
             f"{source[0].upper() + source[1:]}.",
             f"Filter: min {args.min_filings} filings" + (f"; worksite states {','.join(sorted(states))}" if states else "; US-wide"),
             f"Employers: {len(res.cap_exempt)} cap-exempt ({CAP_EXEMPT_NOTE}), {len(res.cap_subject)} cap-subject"
             f", {sum(1 for e in listed if not e['in_tracker'])} not yet in the tracker.", "",
             CAP_EXEMPT_HEADING, ""]
    _table(lines, res.cap_exempt)
    lines.append("")
    if route == "cap_exempt":
        lines.append(f"{res.omitted} cap-subject employers omitted: your route is cap-exempt.")
    else:
        lines += [CAP_SUBJECT_HEADING, ""]
        _table(lines, res.cap_subject)
    (out / "sponsor-discovery.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return (f"{len(rows)} matching filings -> {len(res.cap_exempt)} cap-exempt ({CAP_EXEMPT_NOTE}) and "
            f"{len(res.cap_subject)} cap-subject employers; wrote out/sponsor-discovery.md/.csv")


if __name__ == "__main__":
    print(main(sys.argv[1:]))
