"""The `mira` section: whether to install the Mira autofill extension, for which browser, and the switches the
user chose. Writes the `mira` key of me/settings.yaml and keeps every other key."""
from __future__ import annotations

import mira
from kitsetup.state import Staged

SETTINGS = "settings.yaml"
KEYS = ("install", "browser", "customize", "switches")
BROWSERS = ("chrome", "edge")
CUSTOMIZE = ("no", "settings", "code")
DISMISS_VALUES = tuple(mira.DISMISS_LABELS)  # 4000, 8000, 15000, None


def _switches(value, problems: list[str]) -> None:
    if not isinstance(value, dict):
        problems.append(f"mira.switches: expected a mapping of switch to value, got {type(value).__name__}")
        return
    known = ", ".join(mira.MIRA_DEFAULTS)
    for key, got in value.items():
        where = f"mira.switches.{key}"
        if key not in mira.MIRA_DEFAULTS:
            problems.append(f"{where}: unknown switch; known: {known}")
        elif key == "overlayDismissMs":
            if isinstance(got, bool) or got not in DISMISS_VALUES:
                problems.append(f"{where}: must be one of: 4000, 8000, 15000, null")
        elif not isinstance(got, bool):
            problems.append(f"{where}: expected true or false")


def stage(section: dict, st: Staged, problems: list[str]) -> None:
    if not isinstance(section, dict):
        problems.append(f"mira: expected a mapping, got {type(section).__name__}")
        return
    n = len(problems)
    for key in section:
        if key not in KEYS:
            problems.append(f"mira.{key}: unknown key; known: {', '.join(KEYS)}")
    install = section.get("install")
    if not isinstance(install, bool):
        problems.append("mira.install: expected true or false")
    elif not install:
        for key in section:
            if key in KEYS and key != "install":
                problems.append(f"mira.{key}: leave it out when install is false")
    else:
        if section.get("browser") not in BROWSERS:
            problems.append(f"mira.browser: must be one of: {', '.join(BROWSERS)}")
        customize = section.get("customize")
        if customize not in CUSTOMIZE:
            problems.append(f"mira.customize: must be one of: {', '.join(CUSTOMIZE)}")
        elif "switches" in section:
            if customize == "no":
                problems.append("mira.switches: leave it out when customize is no")
            else:
                _switches(section["switches"], problems)
    if len(problems) > n:
        return
    choice = {k: section[k] for k in KEYS if k in section and section[k] != {}}
    st.update_yaml(SETTINGS, {"mira": choice})
