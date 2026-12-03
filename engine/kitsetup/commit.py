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
KEPT_STATUSES = ("verified", "retired")  # the user's own decisions on a claim: setup never changes these rows
PRIVATE_FILES = ("profile.yaml",)  # owner-only permissions


class CommitError(Exception):
    """The write failed; the message says what, and what was (not) written."""


def _norm(value):
    """A value as the tracker stores it ('' and blank text are NULL)."""
    if isinstance(value, str):
        value = value.strip()
        return value or None
    return value


def _sort_claims(claims: list[dict], existing: dict[str, dict]):
    """(rows to add, (id, changes) to update, number of verified or retired rows kept as they are)."""
    add, update, kept = [], [], 0
    for row in claims:
        old = existing.get(row["claim"])
        if old is None:
            add.append(row)
        elif old["status"] in KEPT_STATUSES:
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


def _same_text(home: Path, rel: str, text: str) -> bool:
    """True when home/rel already holds `text`. Raises CommitError when the existing file cannot be read as UTF-8
    text (or at all), so the user gets one problem line rather than a traceback."""
    path = Path(home) / rel
    if not path.exists():
        return False
    try:
        return path.read_text(encoding="utf-8") == text
    except (OSError, UnicodeDecodeError) as e:
        raise CommitError(f"{rel}: the existing file cannot be read as UTF-8 text ({e}); nothing was written. "
                          f"Move it aside or fix it, then run setup again") from None


def describe(st: Staged) -> list[str]:
    lines = []
    for rel, text in st.files.items():
        path = Path(st.home) / rel
        if _same_text(st.home, rel, text):
            lines.append(f"unchanged {rel}")
        elif path.exists():
            lines.append(f"would write {rel} (the old copy goes to setup/backups/)")
        else:
            lines.append(f"would write {rel}")
    if st.tracks is not None:
        lines.append(f"would sync {len(st.tracks)} tracks")
    if st.claims:
        add, update, kept = _sort_claims(st.claims, _claims_read_only(paths.db()))
        lines.append(f"would add {len(add)} claims, update {len(update)}, keep {kept} (verified or retired)")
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
        if _same_text(st.home, rel, text):
            lines.append(f"unchanged {rel}")
            continue
        backup = _backup(path, now) if path.exists() else None
        _write(path, text, rel in PRIVATE_FILES)
        if backup is None:
            lines.append(f"wrote {rel}")
        else:
            lines.append(f"wrote {rel} (backup: {backup.relative_to(paths.home()).as_posix()})")
    return lines


def _insert(con, row: dict) -> None:
    con.execute(f"INSERT INTO claims ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", list(row.values()))


def _update(con, row_id: int, changes: dict) -> None:
    con.execute(f"UPDATE claims SET {', '.join(f'{k} = ?' for k in changes)} WHERE id = ?",
                [*changes.values(), row_id])


def _tracker_transaction(r: repo.Repo, st: Staged) -> list[str]:
    """Tracks and claims in one transaction: all of them are written, or (on any error) none."""
    rows = [r.clean("claims", row, creating=True) for row in st.claims]  # the tracker's own checks, up front
    lines = []
    with r.connect() as con:  # commits on success, rolls back on any error
        if st.tracks is not None:
            r.sync_tracks(st.tracks, con)
            lines.append(f"tracks: synced {len(st.tracks)}")
        if rows:
            existing = {row["claim"]: dict(row) for row in con.execute("SELECT * FROM claims")}
            add, update, kept = _sort_claims(rows, existing)
            for row in add:
                _insert(con, row)
            for row_id, changes in update:
                _update(con, row_id, changes)
            lines.append(f"claims: added {len(add)}, updated {len(update)}, kept {kept} (verified or retired)")
    return lines


def _remove_new(db: Path, home: Path, home_was_there: bool) -> None:
    """Undo creating tracker.db (and me/ itself) when the tracker write failed."""
    for path in (db, db.with_name(db.name + "-wal"), db.with_name(db.name + "-shm")):
        path.unlink(missing_ok=True)
    if not home_was_there and home.exists() and not any(home.iterdir()):
        home.rmdir()


def _write_tracker(st: Staged) -> list[str]:
    home, db = paths.home(), paths.db()
    home_was_there, db_was_there = home.exists(), db.exists()
    try:
        home.mkdir(parents=True, exist_ok=True)
        r = repo.Repo(db, sent_dir=paths.sent())
        r.init()
        return _tracker_transaction(r, st)
    except (repo.RepoError, sqlite3.Error, OSError) as e:
        if not db_was_there:
            _remove_new(db, home, home_was_there)
        raise CommitError(f"tracker.db: {e}; nothing was written") from None


def commit(st: Staged, now: dt.datetime) -> list[str]:
    """Write the staged tracks and claims in one transaction, then (only if that committed) every staged file:
    atomically, an existing file whose text changes copied to setup/backups/ first. Claims are matched by name;
    a verified or retired claim is never changed. Raises CommitError, with nothing written, if an existing file
    cannot be read or the tracker write fails."""
    for rel, text in st.files.items():  # an unreadable existing file stops everything before the tracker is touched
        _same_text(st.home, rel, text)
    lines = _write_tracker(st) if st.claims or st.tracks is not None else []
    try:
        return _write_files(st, now) + lines
    except OSError as e:
        raise CommitError(f"{e}; the tracker was updated but not every file was written: fix this and run "
                          f"setup again") from None
