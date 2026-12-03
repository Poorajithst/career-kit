"""Posting freshness: how old a posting is, by `posted` (the employer's post date) or `found` (when it was recorded).

Used by the Today page and the Postings page for the "Newest posted / Newest found" sorts and the age chips.
"""
from __future__ import annotations

import datetime as dt

# Age chips: (days, label). Dates are whole days, so "48 h" means posted today, yesterday or the day before.
AGES = (("2", "48 h"), ("7", "7 days"), ("30", "30 days"), ("", "Any"))
# Today page sort control: (key, label). "fit" keeps the frozen default order.
SORTS = (("fit", "Best fit"), ("posted", "Newest posted"), ("found", "Newest found"))
_AGE_KEYS = {k for k, _ in AGES}
_SORT_KEYS = {k for k, _ in SORTS}


def _date(value) -> dt.date | None:
    try:
        return dt.date.fromisoformat(str(value)) if value else None
    except ValueError:
        return None


def age_days(value, today: dt.date) -> int | None:
    d = _date(value)
    return (today - d).days if d else None


def ago(value, today: dt.date) -> str:
    """'2026-11-26' -> '3 days ago' (today 29 Nov); unknown or bad -> ''."""
    n = age_days(value, today)
    if n is None:
        return ""
    if n <= 0:
        return "today"
    return "1 day ago" if n == 1 else f"{n} days ago"


def clean_age(value) -> str:
    return value if value in _AGE_KEYS else ""


def clean_sort(value) -> str:
    return value if value in _SORT_KEYS else "fit"


def within(posting: dict, field: str, age: str, today: dt.date) -> bool:
    """True when the posting's `field` date is at most `age` days old. Any ('') keeps everything; unknown dates
    never count as fresh."""
    if not age:
        return True
    n = age_days(posting.get(field), today)
    return n is not None and n <= int(age)


def newest(rows: list[dict], field: str) -> list[dict]:
    """Newest `field` date first; rows without a date last (newest id first among them)."""
    return sorted(rows, key=lambda p: (bool(_date(p.get(field))), p.get(field) or "", p["id"]), reverse=True)
