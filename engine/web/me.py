"""The person this install belongs to, read from SETTINGS_PATH once per request (Flask g), so an edit to
me/settings.yaml shows on the next page load without a restart."""
from __future__ import annotations

from flask import current_app, g

import person


def get() -> person.Person:
    if "person" not in g:
        g.person = person.load(current_app.config["SETTINGS_PATH"])
        _sync_tracks(g.person)
    return g.person


def _sync_tracks(p: person.Person) -> None:
    """Keep the tracks table in step with settings.yaml, so a track added there works on the next page load."""
    key = tuple(sorted(p.tracks.items()))
    if current_app.config.get("_TRACKS_SYNCED") != key:
        current_app.config["REPO"].sync_tracks(p.tracks)
        current_app.config["_TRACKS_SYNCED"] = key
