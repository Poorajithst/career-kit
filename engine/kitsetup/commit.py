"""Write a Staged set of changes: files under me/ (old copies kept in setup/backups/), then tracker rows.

describe() says what commit() would do and writes nothing (it reads tracker.db read-only, if it exists)."""
from __future__ import annotations

import datetime as dt
import os
import shutil
import sqlite3
from pathlib import Path

import paths
import repo
from kitsetup.state import Staged

CLAIM_FIELDS = ("value", "status", "source", "source_date")  # what setup may change on a claim it wrote before
PRIVATE_FILES = ("profile.yaml",)  # owner-only permissions


def _norm(value):
    """A value as the tracker stores it ('' and blank text are NULL)."""
    if isinstance(value, str):
        value = value.strip()
        return value or None
    return value


def _sort_claims(claims: list[dict], existing: dict[str, dict]):
    """(rows to add, (id, changes) to update, number of verified rows kept as they are)."""
    add, update, kept = [], [], 0
    for row in claims:
        old = existing.get(row["claim"])
        if old is None:
            add.append(row)
        elif old["status"] == "verified":
            kept += 1
        else:
            changes = {k: row.get(k) for k in CLAIM_FIELDS if _norm(row.get(k)) != _norm(old.get(k))}
            if changes:
                update.append((old["id"], changes))
    return add, update, kept


def _claims_read_only(db: Path) -> dict[str, dict]:
    if not db.exists():
        return {}
    con = sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        return {r["claim"]: dict(r) for r in con.execute("SELECT * FROM claims")}
    except sqlite3.OperationalError:
        return {}
    finally:
        con.close()


def _same_text(path: Path, text: str) -> bool:
    return path.exists() and path.read_text(encoding="utf-8") == text


def describe(st: Staged) -> list[str]:
    lines = []
    for rel, text in st.files.items():
        path = Path(st.home) / rel
        if _same_text(path, text):
            lines.append(f"unchanged {rel}")
        elif path.exists():
            lines.append(f"would write {rel} (the old copy goes to setup/backups/)")
        else:
            lines.append(f"would write {rel}")
    if st.tracks is not None:
        lines.append(f"would sync {len(st.tracks)} tracks")
    if st.claims:
        add, update, kept = _sort_claims(st.claims, _claims_read_only(paths.db()))
        lines.append(f"would add {len(add)} claims, update {len(update)}, keep verified {kept}")
    return lines


def _backup(path: Path, now: dt.datetime) -> Path:
    folder = paths.backups()
    folder.mkdir(parents=True, exist_ok=True)
    base = f"{path.name}-{now:%Y%m%d-%H%M%S}"
    dest, n = folder / base, 2
    while dest.exists():
        dest, n = folder / f"{base}-{n}", n + 1
    shutil.copy2(path, dest)  # keeps the mode, so a private file's copy stays private
    return dest


def _write(path: Path, text: str, private: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    if private:
        os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def _write_files(st: Staged, now: dt.datetime) -> list[str]:
    lines = []
    for rel, text in st.files.items():
        path = Path(st.home) / rel
        if _same_text(path, text):
            lines.append(f"unchanged {rel}")
            continue
        backup = _backup(path, now) if path.exists() else None
        _write(path, text, rel in PRIVATE_FILES)
        if backup is None:
            lines.append(f"wrote {rel}")
        else:
            lines.append(f"wrote {rel} (backup: {backup.relative_to(paths.home()).as_posix()})")
    return lines


def _write_tracker(st: Staged) -> list[str]:
    paths.home().mkdir(parents=True, exist_ok=True)
    r = repo.Repo(paths.db(), sent_dir=paths.sent())
    r.init()
    lines = []
    if st.tracks is not None:
        r.sync_tracks(st.tracks)
        lines.append(f"tracks: synced {len(st.tracks)}")
    if st.claims:
        existing = {row["claim"]: row for row in r.list("claims")}
        add, update, kept = _sort_claims(st.claims, existing)
        for row in add:
            r.create("claims", row)
        for row_id, changes in update:
            r.update("claims", row_id, changes)
        lines.append(f"claims: added {len(add)}, updated {len(update)}, kept verified {kept}")
    return lines


def commit(st: Staged, now: dt.datetime) -> list[str]:
    """Write every staged file (atomically; an existing file whose text changes is copied to setup/backups/
    first), then the staged tracks and claims. Claims are matched by name; a verified claim is never changed."""
    lines = _write_files(st, now)
    if st.claims or st.tracks is not None:
        lines += _write_tracker(st)
    return lines
