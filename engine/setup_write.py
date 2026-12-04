"""Write the setup answers into the kit: files under me/ and rows in tracker.db.

Usage: python3 engine/setup_write.py [ANSWERS] [--section NAME ...] [--dry-run]
       python3 engine/setup_write.py --status

ANSWERS defaults to me/setup/answers.yaml. Without --section, every section present in the file is written, in
the order about, contact, links, visa, targets, pack, forms, mira, automation. Every requested section is
checked first; if any problem is found, all of them are printed and nothing is written. --status prints what is
done and what is missing, creates nothing, and exits 0 when nothing required is missing, else 2.

Exit codes: 0 written (or, with --dry-run, the plan printed); 1 problems (nothing written); 3 a question for the
user first (nothing written).
"""
from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

import paths
from kitsetup import about, answers, automationstep, commit, mirastep, packstep, profile, settings, status
from kitsetup.state import Staged

# One stage function per section: stage(section_data, staged, problems). Sections without one cannot be written yet.
STAGERS = {
    "about": about.stage,
    "contact": profile.stage_contact,
    "links": profile.stage_links,
    "visa": settings.stage_visa,
    "targets": settings.stage_targets,
    "pack": packstep.stage,
    "forms": profile.stage_forms,
    "mira": mirastep.stage,
    "automation": automationstep.stage,
}


def _args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="setup_write.py", description="Write the setup answers into the kit.")
    parser.add_argument("answers", nargs="?", help="answers file (default: me/setup/answers.yaml)")
    parser.add_argument("--section", action="append", default=[], metavar="NAME",
                        help=f"write only this section (repeatable): {', '.join(answers.SECTION_ORDER)}")
    parser.add_argument("--status", action="store_true", help="show which sections are done; write nothing")
    parser.add_argument("--dry-run", action="store_true", help="print what would be written; write nothing")
    return parser.parse_args(argv)


def _sections(requested: list[str], data: dict, source: Path, problems: list[str]) -> list[str]:
    """The sections to write (requested, else every one in the file), in SECTION_ORDER, with a problem for each
    one that cannot be written."""
    chosen = []
    for name in requested or [s for s in answers.SECTION_ORDER if s in data]:
        if name not in answers.SECTION_ORDER:
            problems.append(f"--section {name}: unknown section; known: {', '.join(answers.SECTION_ORDER)}")
        elif name not in STAGERS:
            problems.append(f"{name}: this setup writer cannot write that section yet")
        elif name not in data:
            problems.append(f"{name}: not in {source}")
        elif name not in chosen:
            chosen.append(name)
    return [s for s in answers.SECTION_ORDER if s in chosen]


def stage_all(data: dict, sections: list[str], problems: list[str], answers_dir: Path | None = None) -> Staged:
    st = Staged(paths.home(), answers_dir=answers_dir)
    for name in sections:
        try:
            STAGERS[name](data[name], st, problems)
        except ValueError as e:  # an existing file under me/ that cannot be read as YAML
            problems.append(f"{name}: {e}")
    return st


def main(argv: list[str]) -> int:
    args = _args(argv)
    if args.status:
        rows = status.status(paths.home())
        print("\n".join(status.render(rows)))
        return 0 if status.ok(rows) else 2
    source = Path(args.answers) if args.answers else paths.answers()
    problems: list[str] = []
    try:
        data = answers.load(source)
    except answers.AnswersError as e:
        problems += e.problems
        data = e.data
    if data is None:
        print("\n".join(problems))
        return 1
    sections = _sections(args.section, data, source, problems)
    st = stage_all(data, sections, problems, source.resolve().parent)
    if problems:
        print("\n".join(problems))
        return 1
    for warning in st.warnings:
        print(f"warning: {warning}")
    if st.stop:
        print(st.stop)
        return 3
    try:
        lines = commit.describe(st) if args.dry_run else commit.commit(st, dt.datetime.now())
    except commit.CommitError as e:
        print(e)
        return 1
    print("\n".join(lines))
    return 0


def _utf8_console() -> None:
    """Print UTF-8 whatever the console's code page (a Windows pipe defaults to cp1252)."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")


if __name__ == "__main__":
    _utf8_console()
    sys.exit(main(sys.argv[1:]))
