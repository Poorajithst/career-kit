"""Where every per-user file lives.

Everything that belongs to one person sits under one folder, `me/` at the repo root, which git ignores. Set env
KIT_HOME to use another folder. The older per-file overrides (CT_DB, CT_PROFILE, CT_OUT_DIR, CT_PACKETS_DIR,
CT_JD_DIR, CT_API_TOKEN_FILE, CT_AUTOFILL_TOKEN_FILE) still win where callers read them.

Paths are resolved when called, not at import, so tests and tools can switch KIT_HOME at run time.
"""
from __future__ import annotations

import os
from pathlib import Path

ENGINE = Path(__file__).resolve().parent
ROOT = ENGINE.parent


def home() -> Path:
    override = os.environ.get("KIT_HOME")
    return Path(override).expanduser().resolve() if override else ROOT / "me"


def db() -> Path:
    return home() / "tracker.db"


def out() -> Path:
    return home() / "out"


def packets() -> Path:
    return home() / "packets"


def jd() -> Path:
    return home() / "jd"


def sent() -> Path:
    return home() / "sent"


def content() -> Path:
    return home() / "content"


def profile() -> Path:
    return home() / "profile.yaml"


def settings() -> Path:
    return home() / "settings.yaml"


def data() -> Path:
    return home() / "data"


def sources() -> Path:
    return home() / "sources.yaml"


def api_token() -> Path:
    return home() / ".api_token"


def autofill_token() -> Path:
    return home() / ".autofill_token"


def pack() -> Path:
    return home() / "pack.yaml"


def setup_dir() -> Path:
    """Setup answers, drafts and backups."""
    return home() / "setup"


def answers() -> Path:
    return setup_dir() / "answers.yaml"


def backups() -> Path:
    return setup_dir() / "backups"


def sectors_dir() -> Path:
    return ROOT / "sectors"


def packs_dir() -> Path:
    return ROOT / "packs"


def skill_dir() -> Path:
    return ROOT / ".claude" / "skills" / "career"
