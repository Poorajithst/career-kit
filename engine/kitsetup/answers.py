"""The setup answers file (me/setup/answers.yaml): load it and check its top level.

Claude writes the file during /setup; setup_write.py turns each section into files under me/ and tracker rows.
Every problem is reported as `<section>.<field.path>: <problem>`.
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import yaml

SECTION_ORDER = ("about", "contact", "links", "visa", "targets", "pack", "forms", "mira", "automation")
VERSION = 1


class AnswersError(Exception):
    """The answers file cannot be used as it is. `problems` lists every problem found; `data` is the parsed
    mapping when the file parsed as one (so callers can check the sections too), else None."""

    def __init__(self, problems: list[str], data: dict | None = None):
        super().__init__("; ".join(problems))
        self.problems = list(problems)
        self.data = data


def load(path: Path) -> dict:
    """The answers mapping. Raises AnswersError on a read or YAML error, a non-mapping, a wrong
    answers_version or an unknown top-level key."""
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise AnswersError([f"{path}: not found"]) from None
    except (OSError, UnicodeDecodeError) as e:
        raise AnswersError([f"{path}: cannot read ({e})"]) from None
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise AnswersError([f"{path}: not valid YAML ({' '.join(str(e).split())})"]) from None
    if not isinstance(data, dict):
        raise AnswersError([f"{path}: expected a mapping of sections, got {type(data).__name__}"])
    problems = []
    if data.get("answers_version") != VERSION:
        problems.append(f"answers_version: expected {VERSION}, got {data.get('answers_version')!r}")
    known = ("answers_version", *SECTION_ORDER)
    for key in data:
        if key not in known:
            problems.append(f"{key}: unknown section; known: {', '.join(SECTION_ORDER)}")
    if problems:
        raise AnswersError(problems, data)
    return data


def as_date(value, where: str, problems: list[str]) -> dt.date | None:
    """`value` as a date (a YAML date or YYYY-MM-DD text); else a problem at `where` and None."""
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    if isinstance(value, str):
        try:
            return dt.date.fromisoformat(value.strip())
        except ValueError:
            pass
    problems.append(f"{where}: expected a date as YYYY-MM-DD, got {value!r}")
    return None
