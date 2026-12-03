"""Wrappers for the two long-running tools: the resume build and the job sweep.

Used by the Resumes and Sweep pages and by POST /api/v1/build and /api/v1/sweep. The build runs as a subprocess
with a fixed argument list (no shell), the career folder as cwd and a timeout; the variant must be one of the
files in content/variants/ (or master). Nothing here submits an application.
"""
from __future__ import annotations

import pathlib
import re
import subprocess
import sys

import yaml

import repo

BUILD_TIMEOUT = 120
OUTPUT_LIMIT = 4000  # characters of tool output kept for an error message


def variants(career_dir) -> list[str]:
    """'master' plus the stem of every content/variants/*.yaml."""
    found = sorted(p.stem for p in (pathlib.Path(career_dir) / "content" / "variants").glob("*.yaml"))
    return ["master", *found]


def _parse(output: str) -> dict:
    def line(label):
        m = re.search(rf"^{label}:\s*(.*)$", output, re.M)
        return m.group(1).strip() if m else ""
    missing = line("Missing keywords")
    pages, words, pdf = line("Pages"), line("Words"), line("PDF")
    return {"pages": int(pages) if pages.isdigit() else None, "words": int(words) if words.isdigit() else None,
            "missing": [] if missing in ("", "none") else [k.strip() for k in missing.split(",")],
            "pdf": pdf or None}


def build(variant: str, career_dir, runner=subprocess.run, timeout=BUILD_TIMEOUT) -> dict:
    """Run build/build.py for a variant; returns {ok, pages, words, missing, pdf, docx, output}."""
    career_dir = pathlib.Path(career_dir)
    if variant not in variants(career_dir):
        raise repo.ValidationError(f"unknown variant '{variant}'. Choose one of: {', '.join(variants(career_dir))}")
    argv = [sys.executable, str(pathlib.Path(__file__).resolve().parent.parent / "build" / "build.py")]
    if variant != "master":
        argv += ["--variant", f"content/variants/{variant}.yaml"]
    fail = {"ok": False, "built": False, "pages": None, "words": None, "missing": [], "pdf": None, "docx": None}
    try:
        done = runner(argv, cwd=career_dir, capture_output=True, text=True, timeout=timeout, shell=False)
    except subprocess.TimeoutExpired:
        return {**fail, "output": f"Build timed out after {timeout} s"}
    except OSError as e:
        return {**fail, "output": f"could not start the build: {e}"}
    output = ((done.stdout or "") + (done.stderr or "")).strip()
    info = _parse(output)
    docx = None
    if info["pdf"]:                                   # out/docx/<stem>.docx since 30 Nov 2026, else flat out/
        name = pathlib.Path(info["pdf"]).with_suffix(".docx").name
        docx = next((c for c in (f"docx/{name}", name) if (career_dir / "out" / c).is_file()), None)
    if done.returncode != 0:
        if info["pdf"]:                               # files were written but the checks failed
            problems = [l for l in output.splitlines() if l.startswith(("Problem:", "Lint "))]
            headline = problems[0].split(": ", 1)[1] if problems and problems[0].startswith("Problem:") \
                else (problems[0] if problems else f"exit status {done.returncode}")
            return {**fail, **info, "built": True, "docx": docx, "headline": headline,
                    "output": output[-OUTPUT_LIMIT:]}
        return {**fail, "built": False, "output": output[-OUTPUT_LIMIT:] or f"exit status {done.returncode}"}
    return {"ok": True, "built": True, **info, "docx": docx, "output": output}


_LOAD = object()   # sweep_run's default: read the pack from me/pack.yaml


def sweep_run(dry_run: bool, fetchers=None, cfg=None, repo_=None, actor="claude", pk=_LOAD) -> dict:
    """Run the sweep over the feeds in me/sources.yaml, filtered by the pack `pk` (the web passes me.pack();
    None means no pack.yaml yet, which is reported; left out, the pack is read from me/pack.yaml). dry_run writes nothing; a real run also logs a `sweep` event by `actor`.
    Returns {ok, report, added}."""
    import pack
    import paths
    import sweep
    if pk is _LOAD:
        try:
            pk = pack.load()
        except pack.MissingPack as e:
            raise repo.ValidationError(str(e)) from None
    elif pk is None:
        raise repo.ValidationError(str(pack.MissingPack(paths.pack())))
    if cfg is None:
        try:
            cfg = sweep.load_sources()
        except FileNotFoundError as e:
            raise repo.ValidationError(str(e)) from None
    kw = {"connect": repo_.raw_connection} if repo_ is not None else {}
    text = sweep.sweep(cfg, pk, dry_run=dry_run, fetchers=fetchers or sweep.FETCHERS, actor=actor, **kw)
    report = text.splitlines()
    m = re.search(r"(?:added|would add) (\d+) postings\s*$", text)
    return {"ok": True, "report": report, "added": int(m.group(1)) if m else 0}
