"""Checks for the kit's Markdown that Claude follows (the career skill, the setup command).

commands_in and ct_commands compare the `ct.py` commands a page names with the ones ct.py documents;
engine_paths_in lists the engine files a page names; shape_problems finds anything a generic page must not hold.
"""
from __future__ import annotations

import re

import ct

TWO_WORD = ("pack", "data")  # `ct.py pack check`, `ct.py data check`: the second word is part of the command
_CMD = re.compile(r"ct\.py[ \t]+([a-z][a-z-]*)(?:[ \t]+([a-z][a-z-]*))?")
_DOC_LINE = re.compile(r"^\s*python3 engine/ct\.py[ \t]+([a-z][a-z-]*)(?:[ \t]+([a-z][a-z-]*))?", re.M)
_ENGINE_PATH = re.compile(r"(?<![\w/.])engine/[\w./-]*\w")

# Checked everywhere: values that belong to one person or one field.
_ALL_TEXT = (
    ("absolute path", re.compile(r"/home/|/Users/|[A-Za-z]:\\|~/")),
    ("SOC-like code", re.compile(r"\b\d{2}-\d{4}\b")),
    ("dollar figure", re.compile(r"\$\s?\d")),
    ("four-digit year", re.compile(r"\b(?:19|20)\d{2}\b")),
)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# Checked only inside code spans and fenced blocks: steps that need a Unix shell.
_SHELL_ONLY = (("grep", re.compile(r"\bgrep\s")), ("pdftoppm", re.compile(r"pdftoppm")),
               ("pipe", re.compile(r"\|\s")), ("cat", re.compile(r"\bcat\s")))
_FENCE = re.compile(r"^\s*(```|~~~)")
_INLINE_CODE = re.compile(r"`([^`\n]+)`")


def _command(first: str, second: str | None) -> str:
    return f"{first} {second}" if first in TWO_WORD and second else first


def commands_in(text: str) -> set[str]:
    """Every `ct.py <word>` (two words for pack and data) the text names."""
    return {_command(m.group(1), m.group(2)) for m in _CMD.finditer(text)}


def ct_commands() -> set[str]:
    """The commands ct.py documents in its module docstring (lines `python3 engine/ct.py <cmd> ...`)."""
    return {_command(m.group(1), m.group(2)) for m in _DOC_LINE.finditer(ct.__doc__ or "")}


def engine_paths_in(text: str) -> set[str]:
    """Every `engine/...` path the text names."""
    return set(_ENGINE_PATH.findall(text))


def _code_segments(lines):
    """(line number, code text) for every fenced line and every inline code span."""
    in_fence = False
    for n, line in enumerate(lines, 1):
        if _FENCE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            yield n, line
        else:
            for m in _INLINE_CODE.finditer(line):
                yield n, m.group(1)


def shape_problems(text: str) -> list[str]:
    """`line N: <problem>: <line>` for each absolute path, SOC-like code, dollar figure, year, real-looking email,
    and (in code only) shell-only step. Empty when the page is generic."""
    lines = text.splitlines()
    problems = []
    for n, line in enumerate(lines, 1):
        for label, pattern in _ALL_TEXT:
            if pattern.search(line):
                problems.append(f"line {n}: {label}: {line.strip()}")
        for email in _EMAIL.findall(line):
            if not email.lower().endswith("@example.com"):
                problems.append(f"line {n}: email address: {email}")
    for n, code in _code_segments(lines):
        for label, pattern in _SHELL_ONLY:
            if pattern.search(code + " "):
                problems.append(f"line {n}: shell-only step ({label}): {code.strip()}")
    return problems
