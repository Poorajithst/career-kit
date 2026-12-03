"""The person this install belongs to, read from SETTINGS_PATH once per request (Flask g), so an edit to
me/settings.yaml shows on the next page load without a restart."""
from __future__ import annotations

from flask import current_app, g

import person


def get() -> person.Person:
    if "person" not in g:
        g.person = person.load(current_app.config["SETTINGS_PATH"])
    return g.person
