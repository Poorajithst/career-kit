"""The `automation` section of me/settings.yaml: auto-submit switch, daily cap, password-manager label.

Auto-submit is off unless the section is present and valid. A bad value never raises: `load` reports it in
`problem` and answers as if auto-submit were off. Flask-free."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

AUTO_SUBMIT_ATS = ("greenhouse", "lever", "ashby")
PASSWORD_MANAGERS = ("browser", "1password", "bitwarden", "dashlane", "keeper", "lastpass", "proton-pass",
                     "other", "none")
CAP_MIN, CAP_MAX = 1, 10
DEFAULTS = {"auto_submit": False, "daily_cap": 5, "password_manager": "none"}
KEYS = ("auto_submit", "daily_cap", "password_manager")


@dataclass(frozen=True)
class Automation:
    auto_submit: bool
    daily_cap: int
    password_manager: str
    problem: str | None = None


def validate(section: object, where: str = "automation") -> list[str]:
    """Problems with an automation mapping, each as `<where>.<key>: <problem>`. `daily_cap` and
    `password_manager` may be left out (defaults apply); `auto_submit` may not."""
    if not isinstance(section, dict):
        return [f"{where}: expected a mapping, got {type(section).__name__}"]
    problems = [f"{where}.{key}: unknown key; known: {', '.join(KEYS)}" for key in section if key not in KEYS]
    if not isinstance(section.get("auto_submit"), bool):
        problems.append(f"{where}.auto_submit: expected true or false")
    cap = section.get("daily_cap", DEFAULTS["daily_cap"])
    if isinstance(cap, bool) or not isinstance(cap, int) or not CAP_MIN <= cap <= CAP_MAX:
        problems.append(f"{where}.daily_cap: must be a whole number from {CAP_MIN} to {CAP_MAX}")
    if section.get("password_manager", DEFAULTS["password_manager"]) not in PASSWORD_MANAGERS:
        problems.append(f"{where}.password_manager: must be one of: {', '.join(PASSWORD_MANAGERS)}")
    return problems


def read_section(settings_path: Path) -> object | None:
    """The raw `automation` value from the settings file; None when the file, the key or valid YAML is absent."""
    import yaml
    try:
        data = yaml.safe_load(Path(settings_path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError):
        return None
    return data.get("automation") if isinstance(data, dict) else None


def load(settings_path: Path) -> Automation:
    """The automation choices; defaults (auto-submit off) when there are none, and off with `problem` set
    when a value is bad. Never raises on file content."""
    section = read_section(settings_path)
    if section is None:
        return Automation(**DEFAULTS)
    problems = validate(section)
    if problems:
        return Automation(**DEFAULTS, problem=problems[0])
    return Automation(section["auto_submit"], section.get("daily_cap", DEFAULTS["daily_cap"]),
                      section.get("password_manager", DEFAULTS["password_manager"]))
