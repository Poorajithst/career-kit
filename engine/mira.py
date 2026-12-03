"""Mira (the autofill extension): helpers shared by the tracker and the setup status check.

Web-framework-free on purpose: it imports nothing from engine/web, so kitsetup/status.py can use it.
"""
from __future__ import annotations

import hashlib
import pathlib
import sqlite3

CONNECTED_PREFIX = "Mira connected to the tracker"


def read_token(path) -> str | None:
    """The token in `path`, or None when there is no file or it is too short to be one. Never logged."""
    if path is None:
        return None
    try:
        token = pathlib.Path(path).read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return None
    return token if len(token) >= 32 else None


def token_fingerprint(token: str) -> str:
    """First 12 hex characters of sha256(token): names a token in the log without revealing it."""
    return hashlib.sha256(token.encode()).hexdigest()[:12]


def connected_at(db: pathlib.Path, fingerprint: str) -> str | None:
    """The timestamp of the connection row for this token fingerprint, or None. Opens the database read-only, so a
    missing file stays missing."""
    db = pathlib.Path(db)
    if not db.exists():
        return None
    summary = f"{CONNECTED_PREFIX} (token {fingerprint})"
    try:
        con = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    except sqlite3.Error:
        return None
    try:
        row = con.execute("SELECT ts FROM events WHERE actor = 'extension' AND kind = 'note' AND summary = ? "
                          "ORDER BY id LIMIT 1", (summary,)).fetchone()
    except sqlite3.Error:
        return None
    finally:
        con.close()
    return row[0] if row else None
