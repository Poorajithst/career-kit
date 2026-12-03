"""Text lints for a built resume: two field-neutral built-ins plus the pack's own regexes.

The pack names which built-ins to run and may add custom lints; this module only matches lines.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Sequence

# "I" counts only as a capital letter on its own: not after a label word ("Level I", "Phase I/II", "Type I",
# "Title I"), not before "/" or "." ("I/II", "i.e."). my/we/our match in any case but not inside an address
# or dotted name ("my.name@example.com").
_LABELS = ("level", "phase", "type", "title", "part", "stage", "grade", "class", "tier")
_NOT_AFTER_LABEL = "".join(rf"(?<!(?i:{w})\s)" for w in _LABELS)
_FIRST_PERSON = re.compile(
    rf"(?<![\w@])(?<!\w\.){_NOT_AFTER_LABEL}(?:I(?![\w/.@])|(?i:my|we|our)(?![\w@])(?!\.\w))")

BUILTIN = {
    "first_person": _FIRST_PERSON,
    "filler": re.compile(r"responsible for|helped|assisted|results-driven|passionate|team player|"
                         r"strategic thinker|proven track record|spearhead|orchestrat|pioneer", re.IGNORECASE),
}


@dataclass(frozen=True)
class Hit:
    rule: str
    line_no: int
    line: str


def run(text: str, builtin: Sequence[str], custom: Sequence) -> list[Hit]:
    """Hits in text order: by line, then by the order of `builtin` followed by `custom`."""
    rules = [(name, BUILTIN[name]) for name in builtin] + [(c.name, re.compile(c.pattern)) for c in custom]
    hits = []
    for n, line in enumerate(text.splitlines(), 1):
        for name, pattern in rules:
            if pattern.search(line):
                hits.append(Hit(name, n, line.strip()))
    return hits
