"""Top-bar "Links" panel: the user's public links, read from profile.yaml on every request.

The file is read directly (not through autofill.load_profile), so the panel works before `approved: true`; that gate
guards the extension only. Each value is checked on its own: a missing, empty or unsafe value is left out, and a
missing or unreadable file gives no links. Nothing here writes the file.
"""
from __future__ import annotations

import pathlib
import re

import yaml

import autofill
import repo

# (profile key, label, kind), in panel order.
LINKS = (
    ("linkedin", "LinkedIn", "url"),
    ("github", "GitHub", "url"),
    ("medium", "Medium", "url"),
    ("portfolio", "Website", "url"),
    ("scholar", "Google Scholar", "url"),
    ("orcid", "ORCID", "url"),
    ("licenseLookup", "License lookup", "url"),
    ("email", "Email", "email"),
    ("phone", "Phone", "phone"),
)

_EMAIL = re.compile(r"^[^@\s<>\"']+@[^@\s<>\"']+\.[^@\s<>\"']+$")
_PHONE = re.compile(r"^\+?[0-9 ().-]{4,20}$")


def _href(kind: str, value: str) -> str | None:
    """The link target for a checked value, or None when the value is not safe to show."""
    if kind == "url":
        try:
            return autofill.check_http_url(value, https_only=True)
        except repo.ValidationError:
            return None
    if kind == "email":
        return f"mailto:{value}" if _EMAIL.match(value) else None
    if _PHONE.match(value):
        return "tel:" + ("+" if value.startswith("+") else "") + re.sub(r"\D", "", value)
    return None


def public_links(path) -> list[dict]:
    """[{key, label, value, href, external}] for each profile link that is present and valid, in LINKS order."""
    try:
        data = yaml.safe_load(pathlib.Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError):
        return []
    if not isinstance(data, dict):
        return []
    out = []
    for key, label, kind in LINKS:
        value = data.get(key)
        if not isinstance(value, str) or not value.strip():
            continue
        value = value.strip()
        href = _href(kind, value)
        if href:
            out.append({"key": key, "label": label, "value": value, "href": href, "external": kind == "url"})
    return out
