"""The person this install belongs to, read from SETTINGS_PATH once per request (Flask g), so an edit to
me/settings.yaml shows on the next page load without a restart."""
from __future__ import annotations

from flask import current_app, g

import pack as pack_mod
import person


def get() -> person.Person:
    if "person" not in g:
        g.person = person.load(current_app.config["SETTINGS_PATH"])
        _sync_tracks(g.person)
    return g.person


def pack() -> pack_mod.Pack | None:
    """The profession pack, read once per request; None when me/pack.yaml does not exist yet. A pack that
    exists but is invalid raises pack.PackError (the error handler shows the 503 setup page)."""
    if "pack" not in g:
        try:
            g.pack = pack_mod.load(current_app.config["PACK_PATH"])
        except pack_mod.MissingPack:
            g.pack = None
    return g.pack


def _sync_tracks(p: person.Person) -> None:
    """Keep the tracks table in step with settings.yaml, so a track added there works on the next page load."""
    key = tuple(sorted(p.tracks.items()))
    if current_app.config.get("_TRACKS_SYNCED") != key:
        current_app.config["REPO"].sync_tracks(p.tracks)
        current_app.config["_TRACKS_SYNCED"] = key
