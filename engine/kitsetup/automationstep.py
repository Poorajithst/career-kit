"""The `automation` section: auto-submit on or off, the daily cap, and which password manager fills logins.
Writes the `automation` key of me/settings.yaml and keeps every other key. Never takes a password."""
from __future__ import annotations

import automation
from kitsetup.state import Staged

SETTINGS = "settings.yaml"


def stage(section: dict, st: Staged, problems: list[str]) -> None:
    found = automation.validate(section)
    if found:
        problems.extend(found)
        return
    st.update_yaml(SETTINGS, {"automation": {
        "auto_submit": section["auto_submit"],
        "daily_cap": section.get("daily_cap", automation.DEFAULTS["daily_cap"]),
        "password_manager": section.get("password_manager", automation.DEFAULTS["password_manager"]),
    }})
