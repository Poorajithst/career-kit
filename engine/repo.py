"""Repository layer for the career tracker: the ONE place that reads and writes career.db.

Used by the CLI (ct.py), the sweep (via ct.connect) and the web app (engine/web/). Standard library only.

Rules enforced here:
  - table names come from a fixed whitelist; column names are checked against PRAGMA table_info;
  - every value goes through a ? placeholder (parameterized SQL, never string-built values);
  - enums (CHECK ... IN (...)) and ranges (CHECK ... BETWEEN a AND b) are read from the schema and checked
    before SQLite sees them, so callers get a clear message;
  - SQLite runs in WAL mode with foreign keys on, so the CLI and the web app can share the file.

Errors are raised as RepoError subclasses: ValidationError (bad input, HTTP 400), NotFoundError (404),
ConflictError (duplicate or still-referenced row, 409).
"""
from __future__ import annotations

import contextlib
import datetime as dt
import hashlib
import os
import pathlib
import re
import shutil
import sqlite3

import paths

HERE = pathlib.Path(__file__).resolve().parent
SCHEMA = HERE / "schema.sql"

# Tables callers may write to. `wages` is reference data: readable through wage(), never written here.
TABLES = ("employers", "contacts", "postings", "applications", "interactions", "claims", "stories", "tasks",
          "packets", "events")
# Tables (and operations) the generic create/update/delete refuse. Packets have their own Repo methods; events are
# an append-only log (generic create is a note).
WRITE_PROTECTED = {"packets": {"create", "update", "delete"}, "events": {"update", "delete"}}
_PROTECTED_MESSAGE = {"packets": "packets are written by ct.py packet and the packet endpoints only",
                      "events": "events are an append-only log"}
EVENT_KINDS = ("sweep", "score", "skip", "packet", "prefilled", "submitted", "stage", "note")
EVENT_ACTORS = ("claude", "user", "extension")
MAX_EVENT_SUMMARY = 500
GENERIC_EVENT_KINDS = ("note",)   # generic create (API POST /events, ct.py add events): notes only; the rest are internal
OPEN_STAGES = ("applied", "recruiter_screen", "hm_screen", "loop", "offer")
DATE_COLUMNS = frozenset({"due", "next_date", "last_contact", "applied", "found", "posted", "date", "updated"})
TIMESTAMP_COLUMNS = frozenset({"ts", "prepared_at", "prefilled_at", "submitted_at", "approved_at",
                               "auto_claimed_at", "claimed_at"})   # UTC, ...T..Z
MAX_TEXT = 20_000
MAX_LIMIT = 1000
MAX_ID = 2 ** 63 - 1          # SQLite INTEGER range

_ENUM_RE = re.compile(r"CHECK\s*\(\s*(\w+)\s+IN\s*\(([^)]*)\)\s*\)", re.I)
_RANGE_RE = re.compile(r"CHECK\s*\(\s*(\w+)\s+BETWEEN\s+(-?\d+)\s+AND\s+(-?\d+)\s*\)", re.I)
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_UTC_STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


DEFAULT_DATE_COLUMN = {"postings": "found", "applications": "applied", "interactions": "date", "employers": "updated"}


def local_today() -> str:
    """Today's ISO date in the machine's local timezone. Every default date is written from here, never by
    SQLite's date('now'), which is UTC and rolls over at 19:00 EST."""
    return dt.date.today().isoformat()


DECISION_STATUS = {"apply": "tailoring", "stretch": "tailoring", "skip": "skipped"}
_VERDICT_RANK = {"SPONSORS": 0, "LIKELY": 1, "UNCLEAR": 2, "UNSCREENED": 3, "AVOID": 4}
_FIRST_NUMBER = re.compile(r"\d[\d,]*")


def h1b_number(text):
    """First number in an H-1B count note ('~1,106-1,246 LCAs FY2025' -> 1106), or None."""
    m = _FIRST_NUMBER.search(text or "")
    return int(m.group().replace(",", "")) if m else None


def append_note(existing, line) -> str:
    """Notes with `line` added on its own line (existing text kept as is)."""
    existing = (existing or "").rstrip()
    return f"{existing}\n{line}" if existing else line


def _blank_none(value):
    return None if value in (None, "") else value


# Sort keys for employers_view: each returns None for "no value" (sorted last in either direction).
EMPLOYER_SORTS = {
    "name": lambda r: (r["name"] or "").lower() or None,
    "priority": lambda r: None if r["priority"] is None else (r["priority"], (r["name"] or "").lower()),
    "track": lambda r: None if r["track"] is None else (r["track"], (r["name"] or "").lower()),
    "verdict": lambda r: (_VERDICT_RANK.get(r["verdict"], 9), (r["name"] or "").lower()),
    "h1b": lambda r: r["h1b_number"],
    "restrictions": lambda r: _blank_none((r["restrictions"] or "").strip().lower()),
    "postings": lambda r: (r["posting_count"], r["found_count"]),
}


# Columns added after a database was first created: CREATE TABLE IF NOT EXISTS never adds them, so init() does.
ADDED_COLUMNS = (("postings", "posted", "TEXT"),)


_PACKETS_TABLE = re.compile(r"CREATE TABLE IF NOT EXISTS packets \(.*?\n\);", re.S)
# init() runs all of schema.sql (these indexes included) on the old table first, so a future index on a column new to
# packets must not go in schema.sql's executescript run: create it after _migrate_packets has rebuilt the table.
_PACKETS_INDEXES = re.compile(r"CREATE INDEX IF NOT EXISTS \w+ ON packets\b[^;]*;")


def _packets_need_rebuild(con) -> bool:
    row = con.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'packets'").fetchone()
    return row is not None and "'approved'" not in row[0]


def _migrate_packets(con) -> bool:
    """Rebuild a packets table made by Plans 1-4 (its status CHECK lacks 'approved'; CHECKs cannot be altered)
    with the packets DDL of schema.sql, keeping every row and value. True when it rebuilt; a no-op afterwards.
    `ct.py init` and the web app start can run it at once, so the table is checked again under the write lock."""
    if not _packets_need_rebuild(con):
        return False
    con.execute("BEGIN IMMEDIATE")
    if not _packets_need_rebuild(con):           # another init migrated it between the first look and the lock
        return False
    schema = SCHEMA.read_text(encoding="utf-8")
    new_ddl = _PACKETS_TABLE.search(schema).group(0).replace("packets (", "packets_v2 (", 1)
    cols = ", ".join(r[1] for r in con.execute("PRAGMA table_info(packets)"))
    con.execute(new_ddl)
    con.execute(f"INSERT INTO packets_v2 ({cols}) SELECT {cols} FROM packets")
    con.execute("DROP TABLE packets")
    con.execute("ALTER TABLE packets_v2 RENAME TO packets")
    for index in _PACKETS_INDEXES.findall(schema):
        con.execute(index)
    return True


def _add_missing_columns(con) -> None:
    for table, column, decl in ADDED_COLUMNS:
        have = {row[1] for row in con.execute(f"PRAGMA table_info({table})")}
        if have and column not in have:
            con.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")


class RepoError(Exception):
    """Base class for every error this layer raises on purpose. `code`, when set, is the API error code to send
    (e.g. "profile_not_approved"); otherwise the API maps the class to validation / not_found / conflict."""

    def __init__(self, message: str = "", code: str | None = None):
        super().__init__(message)
        self.code = code


class ValidationError(RepoError):
    """The input is not acceptable (unknown table/column, bad enum, wrong type, missing required field)."""


class NotFoundError(RepoError):
    """The requested row does not exist."""


class ConflictError(RepoError):
    """The write clashes with existing data (UNIQUE constraint, or rows still referencing this one)."""


def _require_table(table):
    if table not in TABLES:
        raise ValidationError(f"unknown table '{table}'. Tables: {', '.join(TABLES)}")


def _guard_write(table, op):
    if op in WRITE_PROTECTED.get(table, ()):
        raise ValidationError(_PROTECTED_MESSAGE[table])


def _integrity(e: sqlite3.IntegrityError) -> RepoError:
    msg = str(e)
    if "UNIQUE" in msg:
        return ConflictError(f"duplicate: {msg}")
    if "FOREIGN KEY" in msg:
        return ValidationError(f"a referenced row does not exist ({msg})")
    return ValidationError(f"rejected: {msg}")


integrity_error = _integrity     # public name for repo_packets


def sha_mismatch(expected: str, found: str) -> ConflictError:
    """The 409 resume_sha_mismatch error (contract 3.3 message)."""
    return ConflictError(f"frozen resume changed on disk (expected {expected[:12]}…, found {found[:12]}…); "
                         "rebuild the packet", code="resume_sha_mismatch")


def _utc_stamp(when: dt.datetime) -> str:
    return when.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _event_id(value, name):
    if value is None:
        return None
    try:
        value = int(value)
    except (TypeError, ValueError):
        raise ValidationError(f"{name} must be a whole number, got '{value}'") from None
    if not 1 <= value <= MAX_ID:
        raise ValidationError(f"{name} must be between 1 and {MAX_ID}")
    return value


def insert_event(con, kind, summary, actor="claude", posting_id=None, application_id=None) -> dict:
    """Append one event on `con`, inside the caller's transaction. Returns the new row as a dict.

    Used by Repo.log_event and by sweep.sweep, which holds its own connection. Summary is trimmed to 500 characters.
    """
    if kind not in EVENT_KINDS:
        raise ValidationError(f"kind must be one of: {', '.join(EVENT_KINDS)} (got '{kind}')")
    if actor not in EVENT_ACTORS:
        raise ValidationError(f"actor must be one of: {', '.join(EVENT_ACTORS)} (got '{actor}')")
    summary = str(summary or "").strip()[:MAX_EVENT_SUMMARY]
    if not summary:
        raise ValidationError("summary cannot be empty")
    params = (kind, _event_id(posting_id, "posting_id"), _event_id(application_id, "application_id"), actor, summary)
    new_id = con.execute("INSERT INTO events (kind, posting_id, application_id, actor, summary) VALUES (?, ?, ?, ?, ?)",
                         params).lastrowid
    cur = con.execute("SELECT * FROM events WHERE id = ?", (new_id,))
    return dict(zip([c[0] for c in cur.description], cur.fetchone()))


from repo_packets import PacketsMixin  # noqa: E402  (after the errors and helpers it uses)


class Repo(PacketsMixin):
    def __init__(self, db_path=None, sent_dir=None, packets_dir=None, jd_dir=None, out_dir=None):
        # Defaults live under the user's folder (paths.home()); $CT_DB still wins for the database.
        self.db_path = pathlib.Path(db_path or os.environ.get("CT_DB") or paths.db())
        self.sent_dir = pathlib.Path(sent_dir or paths.sent())
        self.packets_dir = pathlib.Path(packets_dir or paths.packets())
        self.jd_dir = pathlib.Path(jd_dir or paths.jd())
        self.out_dir = pathlib.Path(out_dir or paths.out())
        self._meta: dict[str, dict] = {}

    # ---- connections -------------------------------------------------------------------------------------------
    def raw_connection(self) -> sqlite3.Connection:
        """A configured connection the caller owns (used by sweep.py through ct.connect)."""
        con = sqlite3.connect(self.db_path, timeout=10)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys = ON")
        con.execute("PRAGMA busy_timeout = 5000")
        con.execute("PRAGMA journal_mode = WAL")
        return con

    @contextlib.contextmanager
    def connect(self):
        """Connection that commits on success, rolls back on error and always closes."""
        con = self.raw_connection()
        try:
            yield con
            con.commit()
        except BaseException:
            con.rollback()
            raise
        finally:
            con.close()

    def exists(self) -> bool:
        return self.db_path.exists()

    def init(self) -> str:
        with self.connect() as con:
            con.executescript(SCHEMA.read_text(encoding="utf-8"))
            _migrate_packets(con)
            _add_missing_columns(con)
        self._meta.clear()
        return f"initialised {self.db_path}"

    def _check_track(self, table, clean) -> None:
        """employers.track must be one of the user's tracks; say which, and where tracks come from."""
        if table != "employers" or clean.get("track") is None:
            return
        with self.connect() as con:
            if con.execute("SELECT 1 FROM tracks WHERE id = ?", (clean["track"],)).fetchone() is None:
                raise ValidationError(f"unknown track {clean['track']}: tracks come from settings.yaml (tracks); add it "
                                      f"there, then reload a page or run python3 engine/ct.py init")

    def sync_tracks(self, tracks: dict[int, str], con=None) -> None:
        """Write the user's role tracks (id -> name, from settings.yaml) into the tracks table. With `con`, inside
        the caller's transaction."""
        if con is None:
            with self.connect() as own:
                return self.sync_tracks(tracks, own)
        for track_id, name in sorted(tracks.items()):
            con.execute("INSERT INTO tracks (id, name) VALUES (?, ?) "
                        "ON CONFLICT(id) DO UPDATE SET name = excluded.name", (int(track_id), str(name)))

    # ---- schema metadata ---------------------------------------------------------------------------------------
    def meta(self, table) -> dict:
        """Columns, types, required fields, enums and ranges for a writable table (cached per Repo)."""
        _require_table(table)
        if table not in self._meta:
            with self.connect() as con:
                info = con.execute(f"PRAGMA table_info({table})").fetchall()
                row = con.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)).fetchone()
            if not info:
                raise ValidationError(f"table '{table}' is missing; run: python3 engine/ct.py init")
            ddl = row["sql"] if row else ""
            enums = {}
            for col, raw in _ENUM_RE.findall(ddl):
                vals = [v.strip().strip("'\"") for v in raw.split(",")]
                enums[col] = [int(v) if v.lstrip("-").isdigit() else v for v in vals]
            self._meta[table] = {
                "columns": [r["name"] for r in info],
                "types": {r["name"]: (r["type"] or "TEXT").upper() for r in info},
                "required": [r["name"] for r in info if r["notnull"] and r["dflt_value"] is None and not r["pk"]],
                "enums": enums,
                "ranges": {c: [int(lo), int(hi)] for c, lo, hi in _RANGE_RE.findall(ddl)},
            }
        return self._meta[table]

    def columns(self, table):
        return list(self.meta(table)["columns"])

    def describe(self) -> dict:
        """Schema summary for every writable table (used by the API index)."""
        out = {}
        for t in TABLES:
            m = self.meta(t)
            out[t] = {"columns": m["columns"], "types": m["types"], "required": m["required"],
                      "enums": m["enums"], "ranges": m["ranges"]}
        return out

    # ---- validation --------------------------------------------------------------------------------------------
    def _coerce(self, table, col, value):
        m = self.meta(table)
        if isinstance(value, str):
            value = value.strip()
            if value == "":
                return None
        if value is None:
            return None
        if isinstance(value, bool):
            value = int(value)
        if not isinstance(value, (str, int, float)):
            raise ValidationError(f"{col}: expected text or a number, got {type(value).__name__}")
        if isinstance(value, str) and len(value) > MAX_TEXT:
            raise ValidationError(f"{col}: longer than {MAX_TEXT} characters")
        if m["types"].get(col) == "INTEGER":
            try:
                if isinstance(value, float) and not value.is_integer():
                    raise ValueError
                value = int(value)
            except (TypeError, ValueError):
                raise ValidationError(f"{col}: expected a whole number, got '{value}'") from None
        if col in m["enums"] and value not in m["enums"][col]:
            raise ValidationError(f"{col} must be one of: {', '.join(map(str, m['enums'][col]))} (got '{value}')")
        if col in m["ranges"]:
            lo, hi = m["ranges"][col]
            if not lo <= value <= hi:
                raise ValidationError(f"{col} must be between {lo} and {hi} (got {value})")
        if col in DATE_COLUMNS:
            try:
                if not _ISO_DATE.match(str(value)):
                    raise ValueError
                dt.date.fromisoformat(str(value))
            except ValueError:
                raise ValidationError(f"{col}: expected a date as YYYY-MM-DD, got '{value}'") from None
        if col in TIMESTAMP_COLUMNS:
            try:
                if not _UTC_STAMP.match(str(value)):
                    raise ValueError
                dt.datetime.strptime(str(value), "%Y-%m-%dT%H:%M:%SZ")
            except ValueError:
                raise ValidationError(f"{col}: expected a UTC time as YYYY-MM-DDTHH:MM:SSZ, got '{value}'") from None
        return value

    def clean(self, table, data, *, creating=False) -> dict:
        """Validate a column -> value mapping for a write. Returns a new dict; never mutates `data`."""
        if not isinstance(data, dict):
            raise ValidationError("expected an object of column: value pairs")
        cols = self.meta(table)["columns"]
        writable = [c for c in cols if c != "id"]
        out = {}
        for k, v in data.items():
            if k not in writable:
                raise ValidationError(f"unknown column '{k}' for {table}. Columns: {', '.join(writable)}")
            out[k] = self._coerce(table, k, v)
        if not out:
            raise ValidationError("no fields given")
        if creating:
            missing = [c for c in self.meta(table)["required"] if out.get(c) is None]
            if missing:
                raise ValidationError(f"{table}: required field(s) missing: {', '.join(missing)}")
        return out

    def _filters(self, table, filters) -> dict:
        cols = self.meta(table)["columns"]
        out = {}
        for k, v in (filters or {}).items():
            if k not in cols:
                raise ValidationError(f"unknown column '{k}' for {table}. Columns: {', '.join(cols)}")
            out[k] = None if v in ("", None) else (self._coerce(table, k, v) if k != "id" else self._id(v))
        return out

    # ---- generic CRUD ------------------------------------------------------------------------------------------
    def list(self, table, filters=None, order=None, limit=None, offset=0) -> list[dict]:
        """Rows matching equality filters. order: a column name, '-' prefix for descending."""
        filt = self._filters(table, filters)
        where = " AND ".join(f"{k} IS NULL" if v is None else f"{k} = ?" for k, v in filt.items())
        params = [v for v in filt.values() if v is not None]
        order_sql = "id"
        if order:
            col, desc = (order[1:], True) if order.startswith("-") else (order, False)
            if col not in self.meta(table)["columns"]:
                raise ValidationError(f"cannot order by '{col}'")
            order_sql = f"{col} {'DESC' if desc else 'ASC'}, id"
        sql = f"SELECT * FROM {table}" + (f" WHERE {where}" if where else "") + f" ORDER BY {order_sql}"
        if limit is not None:
            try:
                limit, offset = int(limit), int(offset or 0)
            except (TypeError, ValueError):
                raise ValidationError("limit and offset must be whole numbers") from None
            if not 1 <= limit <= MAX_LIMIT or offset < 0:
                raise ValidationError(f"limit must be 1-{MAX_LIMIT} and offset >= 0")
            sql += " LIMIT ? OFFSET ?"
            params += [limit, offset]
        with self.connect() as con:
            return [dict(r) for r in con.execute(sql, params)]

    def count(self, table, filters=None) -> int:
        filt = self._filters(table, filters)
        where = " AND ".join(f"{k} IS NULL" if v is None else f"{k} = ?" for k, v in filt.items())
        with self.connect() as con:
            return con.execute(f"SELECT COUNT(*) FROM {table}" + (f" WHERE {where}" if where else ""),
                               [v for v in filt.values() if v is not None]).fetchone()[0]

    def get(self, table, row_id) -> dict:
        _require_table(table)
        row_id = self._id(row_id)
        with self.connect() as con:
            row = con.execute(f"SELECT * FROM {table} WHERE id = ?", (row_id,)).fetchone()
        if row is None:
            raise NotFoundError(f"{table} #{row_id} not found")
        return dict(row)

    def create(self, table, data) -> dict:
        _require_table(table)
        _guard_write(table, "create")
        if table == "events" and isinstance(data, dict):
            # Generic notes are by claude (contract 2) and stamped by the server: body actor and ts are ignored.
            data = {**{k: v for k, v in data.items() if k not in ("actor", "ts")}, "actor": "claude"}
        clean = self.clean(table, data, creating=True)
        self._check_track(table, clean)
        if table == "events" and clean.get("kind") not in GENERIC_EVENT_KINDS:
            raise ValidationError("events: only kind 'note' can be added here; the tracker writes the other kinds "
                                  "itself", code="event_kind_not_allowed")
        stamp = DEFAULT_DATE_COLUMN.get(table)
        if stamp and stamp not in clean:
            clean = {**clean, stamp: local_today()}
        sql = f"INSERT INTO {table} ({', '.join(clean)}) VALUES ({', '.join('?' * len(clean))})"
        try:
            with self.connect() as con:
                new_id = con.execute(sql, list(clean.values())).lastrowid
        except sqlite3.IntegrityError as e:
            raise _integrity(e) from None
        return self.get(table, new_id)

    def update(self, table, row_id, data, *, actor="claude") -> dict:
        """Update one row. An application whose stage changes gets a `stage` event (by `actor`) in the same
        transaction."""
        _require_table(table)
        _guard_write(table, "update")
        row_id = self._id(row_id)
        clean = self._clean_update(table, data)
        self._check_track(table, clean)
        self._update_tx(table, row_id, clean, actor)
        return self.get(table, row_id)

    def _clean_update(self, table, data) -> dict:
        clean = self.clean(table, data)
        if table == "employers" and "updated" not in clean:
            clean = {**clean, "updated": local_today()}
        for col in self.meta(table)["required"]:
            if col in clean and clean[col] is None:
                raise ValidationError(f"{col} cannot be empty")
        return clean

    def _update_tx(self, table, row_id, clean, actor, event=None):
        """One transaction: the UPDATE, a `stage` event when an application's stage changes, and `event`
        ((kind, summary), recorded against this posting) when given."""
        sql = f"UPDATE {table} SET {', '.join(f'{k} = ?' for k in clean)} WHERE id = ?"
        try:
            with self.connect() as con:
                old = None
                if table == "applications" and "stage" in clean:
                    old = con.execute("SELECT stage, posting_id FROM applications WHERE id = ?", (row_id,)).fetchone()
                if con.execute(sql, [*clean.values(), row_id]).rowcount == 0:
                    raise NotFoundError(f"{table} #{row_id} not found")
                if old is not None and old["stage"] != clean["stage"]:
                    insert_event(con, "stage", f"stage {old['stage']} -> {clean['stage']}", actor,
                                 posting_id=old["posting_id"], application_id=row_id)
                if event:
                    insert_event(con, event[0], event[1], actor, posting_id=row_id)
        except sqlite3.IntegrityError as e:
            raise _integrity(e) from None

    def references(self, table, row_id) -> dict:
        """{referencing_table: count} of rows that point at table #row_id through a foreign key."""
        row_id = self._id(row_id)
        refs = {}
        with self.connect() as con:
            for other in TABLES:
                for fk in con.execute(f"PRAGMA foreign_key_list({other})"):
                    if fk["table"] == table:
                        n = con.execute(f"SELECT COUNT(*) FROM {other} WHERE {fk['from']} = ?", (row_id,)).fetchone()[0]
                        if n:
                            refs[other] = refs.get(other, 0) + n
        return refs

    def delete(self, table, row_id) -> dict:
        """Delete one row, but only when nothing references it. Returns the deleted row."""
        _require_table(table)
        _guard_write(table, "delete")
        row = self.get(table, row_id)
        refs = self.references(table, row["id"])
        if refs:
            detail = ", ".join(f"{t} ({n})" for t, n in refs.items())
            raise ConflictError(f"{table} #{row['id']} is still referenced by {detail}; change or delete those first")
        with self.connect() as con:
            con.execute(f"DELETE FROM {table} WHERE id = ?", (row["id"],))
        return row

    @staticmethod
    def _id(row_id) -> int:
        try:
            value = int(row_id)
        except (TypeError, ValueError):
            raise ValidationError(f"id must be a whole number, got '{row_id}'") from None
        if not 1 <= value <= MAX_ID:
            raise ValidationError(f"id must be between 1 and {MAX_ID}")
        return value

    # ---- campaign queries --------------------------------------------------------------------------------------
    def due(self, days=7, owner: str | None = None) -> list[dict]:
        """Open tasks, application follow-ups and contact follow-ups due within `days` (overdue included).
        Follow-ups belong to `owner` (the user, from settings); tasks keep their own owner."""
        try:
            days = int(days)
        except (TypeError, ValueError):
            raise ValidationError("days must be a whole number") from None
        if not 0 <= days <= 3650:
            raise ValidationError("days must be between 0 and 3650")
        horizon = (dt.date.today() + dt.timedelta(days=days)).isoformat()
        stages = ",".join("?" * len(OPEN_STAGES))
        with self.connect() as con:
            tasks = con.execute(
                "SELECT 'task' AS kind, id, due AS date, title AS item, owner FROM tasks "
                "WHERE status IN ('todo','doing','blocked') AND due IS NOT NULL AND due <= ? ORDER BY due",
                (horizon,)).fetchall()
            apps = con.execute(
                "SELECT 'application' AS kind, a.id, a.next_date AS date, "
                "e.name || ': ' || COALESCE(a.next_action,'follow up') AS item, ? AS owner "
                "FROM applications a JOIN postings p ON p.id = a.posting_id JOIN employers e ON e.id = p.employer_id "
                f"WHERE a.stage IN ({stages}) AND a.next_date IS NOT NULL AND a.next_date <= ? ORDER BY a.next_date",
                (owner, *OPEN_STAGES, horizon)).fetchall()
            people = con.execute(
                "SELECT 'contact' AS kind, id, next_date AS date, name AS item, ? AS owner FROM contacts "
                "WHERE status NOT IN ('declined','cold') AND next_date IS NOT NULL AND next_date <= ? ORDER BY next_date",
                (owner, horizon)).fetchall()
        return sorted((dict(r) for r in (*tasks, *apps, *people)), key=lambda r: r["date"])

    def pipeline(self) -> dict:
        """Counts by application stage and by posting status; every enum value is present, zero or not."""
        stages = self.meta("applications")["enums"]["stage"]
        statuses = self.meta("postings")["enums"]["status"]
        with self.connect() as con:
            a = dict(con.execute("SELECT stage, COUNT(*) FROM applications GROUP BY stage").fetchall())
            p = dict(con.execute("SELECT status, COUNT(*) FROM postings GROUP BY status").fetchall())
        return {
            "applications": {s: a.get(s, 0) for s in stages},
            "postings": {s: p.get(s, 0) for s in statuses},
            "open_applications": sum(a.get(s, 0) for s in OPEN_STAGES),
        }

    def postings_found(self) -> list[dict]:
        """Postings not yet scored or acted on (status = found), with the employer's name and verdict."""
        with self.connect() as con:
            return [dict(r) for r in con.execute(
                "SELECT p.*, e.name AS employer, e.verdict AS employer_verdict FROM postings p "
                "JOIN employers e ON e.id = p.employer_id WHERE p.status = 'found' "
                "ORDER BY p.fit IS NULL, p.fit DESC, p.found DESC, p.id DESC")]

    # ---- page views (joined reads) and scoring -----------------------------------------------------------------
    def postings_view(self, status=None, employer_id=None, fit=None, q=None, posting_id=None) -> list[dict]:
        """Postings with employer name/verdict and any application. fit: 1-5, or 'none' for unscored."""
        where, params = [], []
        if posting_id not in (None, ""):
            where.append("p.id = ?")
            params.append(self._id(posting_id))
        if status not in (None, ""):
            where.append("p.status = ?")
            params.append(self._coerce("postings", "status", status))
        if employer_id not in (None, ""):
            where.append("p.employer_id = ?")
            params.append(self._id(employer_id))
        if fit == "none":
            where.append("p.fit IS NULL")
        elif fit not in (None, ""):
            where.append("p.fit = ?")
            params.append(self._coerce("postings", "fit", fit))
        if q not in (None, "") and str(q).strip():
            like = "%" + str(q).strip()[:200].replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            where.append("(p.title LIKE ? ESCAPE '\\' OR p.location LIKE ? ESCAPE '\\' OR e.name LIKE ? ESCAPE '\\')")
            params += [like, like, like]
        sql = ("SELECT p.*, e.name AS employer, e.verdict AS employer_verdict, e.priority AS employer_priority, "
               "a.id AS application_id, a.stage AS application_stage FROM postings p "
               "JOIN employers e ON e.id = p.employer_id LEFT JOIN applications a ON a.posting_id = p.id"
               + (" WHERE " + " AND ".join(where) if where else "")
               + " ORDER BY p.fit IS NULL, p.fit DESC, p.found DESC, p.id DESC")
        with self.connect() as con:
            return [dict(r) for r in con.execute(sql, params)]

    def applications_view(self, application_id=None) -> list[dict]:
        """Applications with posting title/url, employer and referral contact name, soonest next step first."""
        where, params = "", []
        if application_id not in (None, ""):
            where, params = " WHERE a.id = ?", [self._id(application_id)]
        with self.connect() as con:
            return [dict(r) for r in con.execute(
                "SELECT a.*, p.title, p.url, p.location, p.employer_id, e.name AS employer, "
                "c.name AS referral_name FROM applications a JOIN postings p ON p.id = a.posting_id "
                "JOIN employers e ON e.id = p.employer_id LEFT JOIN contacts c ON c.id = a.referral_contact_id"
                + where + " ORDER BY a.next_date IS NULL, a.next_date, a.applied DESC, a.id DESC", params)]

    def employers_view(self, sort="priority", desc=False) -> list[dict]:
        """Employers with posting and contact counts, sorted by a whitelisted key (unknown keys fall back to
        priority). Empty values always sort last."""
        with self.connect() as con:
            rows = [dict(r) for r in con.execute(
                "SELECT e.*, "
                "(SELECT COUNT(*) FROM postings p WHERE p.employer_id = e.id) AS posting_count, "
                "(SELECT COUNT(*) FROM postings p WHERE p.employer_id = e.id AND p.status = 'found') AS found_count, "
                "(SELECT COUNT(*) FROM contacts c WHERE c.employer_id = e.id) AS contact_count "
                "FROM employers e ORDER BY e.name COLLATE NOCASE")]
        for r in rows:
            r["h1b_number"] = h1b_number(r.get("h1b_count"))
        key = EMPLOYER_SORTS.get(sort, EMPLOYER_SORTS["priority"])
        present = [r for r in rows if key(r) is not None]
        missing = [r for r in rows if key(r) is None]
        return sorted(present, key=key, reverse=bool(desc)) + missing

    def score_posting(self, posting_id, fit, decision, reason="", status=None, *, actor="claude") -> dict:
        """Record an apply-or-skip call: sets fit and status, appends a dated line to notes.

        decision: apply | stretch | skip. status defaults from the decision (apply/stretch -> tailoring,
        skip -> skipped); an explicit status wins. Writes a `score` event (`skip` when the decision is skip) in the
        same transaction. Never submits anything.
        """
        decision = (decision or "").strip().lower()
        if decision not in DECISION_STATUS:
            raise ValidationError(f"decision must be one of: {', '.join(DECISION_STATUS)} (got '{decision}')")
        if fit in (None, ""):
            raise ValidationError("fit is required (1-5)")
        reason = " ".join(str(reason or "").split())
        if decision == "skip" and not reason:
            raise ValidationError("give a reason when skipping, so the call can be checked later")
        current = self.get("postings", posting_id)
        fit = self._coerce("postings", "fit", fit)
        # Same note format the CLI scoring uses: "score 2026-11-27: fit 2; SKIP: <reason>".
        label = {"apply": "APPLY", "stretch": "APPLY AS STRETCH", "skip": "SKIP"}[decision]
        call = f"fit {fit}; {label}" + (f": {reason}" if reason else "")
        clean = self._clean_update("postings", {
            "fit": fit,
            "status": status or DECISION_STATUS[decision],
            "notes": append_note(current.get("notes"), f"score {dt.date.today().isoformat()}: {call}"),
        })
        self._update_tx("postings", current["id"], clean, actor, ("skip" if decision == "skip" else "score", call))
        return self.get("postings", current["id"])

    def skip_postings(self, ids, reason="", *, actor="claude") -> int:
        """Mark several postings skipped in one transaction, appending a dated note and a `skip` event to each.
        Returns the count."""
        clean_ids = sorted({self._id(i) for i in (ids or [])})
        if not clean_ids:
            raise ValidationError("select at least one posting")
        if len(clean_ids) > MAX_LIMIT:
            raise ValidationError(f"at most {MAX_LIMIT} postings at once")
        reason = " ".join(str(reason or "").split())[:500]
        line = f"score {dt.date.today().isoformat()}: SKIP (bulk)" + (f": {reason}" if reason else "")
        with self.connect() as con:
            marks = ",".join("?" * len(clean_ids))
            found = con.execute(f"SELECT id, notes FROM postings WHERE id IN ({marks})", clean_ids).fetchall()
            if len(found) != len(clean_ids):
                missing = sorted(set(clean_ids) - {r["id"] for r in found})
                raise NotFoundError(f"postings not found: {', '.join(map(str, missing))}")
            for r in found:
                con.execute("UPDATE postings SET status = 'skipped', notes = ? WHERE id = ?",
                            (append_note(r["notes"], line), r["id"]))
                insert_event(con, "skip", "SKIP (bulk)" + (f": {reason}" if reason else ""), actor, posting_id=r["id"])
        return len(clean_ids)

    def log_send(self, posting_id, file, *, actor="claude") -> dict:
        """Record that a resume file was sent for a posting.

        Creates the application row with the file's sha256, marks the posting applied and keeps a byte-for-byte
        copy in sent_dir as <sha[:12]>_<name>, with a `submitted` event. All or nothing: a failed copy rolls the
        database back.
        """
        path = pathlib.Path(file)
        if not path.is_file():
            raise ValidationError(f"resume file not found: {path}")
        posting_id = self._id(posting_id)
        try:
            with self.connect() as con:
                return self._log_send(con, posting_id, path, actor)
        except sqlite3.IntegrityError as e:
            raise ConflictError(f"rejected: {e} (already applied? update the application instead)") from None

    def _log_send(self, con, posting_id, path, actor, *, expect_sha=None, summary=None) -> dict:
        """log_send inside the caller's transaction; the sent copy is written last. With expect_sha, a file whose
        SHA-256 differs is refused (resume_sha_mismatch) before anything is written."""
        data = path.read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        if expect_sha is not None and sha != expect_sha:
            raise sha_mismatch(expect_sha, sha)
        if con.execute("SELECT 1 FROM postings WHERE id = ?", (posting_id,)).fetchone() is None:
            raise NotFoundError(f"postings #{posting_id} not found")
        app_id = con.execute(
            "INSERT INTO applications (posting_id, resume_file, resume_sha256, applied) "
            "VALUES (?, ?, ?, ?)", (posting_id, path.name, sha, local_today())).lastrowid
        con.execute("UPDATE postings SET status = 'applied' WHERE id = ?", (posting_id,))
        insert_event(con, "submitted", summary or f"sent {path.name} (sha256 {sha[:12]})", actor,
                     posting_id=posting_id, application_id=app_id)
        copy = self.sent_dir / f"{sha[:12]}_{path.name}"
        self.sent_dir.mkdir(parents=True, exist_ok=True)
        copy.write_bytes(data)
        return {"application_id": app_id, "posting_id": posting_id, "sha256": sha, "file": path.name,
                "copy": str(copy)}

    # ---- events (activity log) -----------------------------------------------------------------------------------
    def log_event(self, kind, summary, *, actor="claude", posting_id=None, application_id=None, con=None) -> dict:
        """Append one event. With `con`, it is written inside the caller's transaction."""
        if con is not None:
            return insert_event(con, kind, summary, actor, posting_id, application_id)
        try:
            with self.connect() as own:
                return insert_event(own, kind, summary, actor, posting_id, application_id)
        except sqlite3.IntegrityError as e:
            raise _integrity(e) from None

    def record_extension_connected(self, fingerprint: str) -> bool:
        """Log that the extension made its first authenticated call with the token named by `fingerprint`. One row
        per fingerprint; returns whether this call inserted it."""
        import mira
        summary = f"{mira.CONNECTED_PREFIX} (token {fingerprint})"
        with self.connect() as con:
            if con.execute("SELECT 1 FROM events WHERE actor = 'extension' AND kind = 'note' AND summary = ?",
                           (summary,)).fetchone():
                return False
            insert_event(con, "note", summary, actor="extension")
        return True

    def events_by_day(self, days=7, *, today=None) -> list[tuple[str, list[dict]]]:
        """Events of the last `days` local days (1-90), grouped by local date, newest day and newest event first.
        Each row gains `employer`, `title` (from its posting, if any) and local `day` and `time` (HH:MM)."""
        try:
            days = int(days)
        except (TypeError, ValueError):
            raise ValidationError("days must be a whole number") from None
        if not 1 <= days <= 90:
            raise ValidationError("days must be between 1 and 90")
        today = today or dt.date.today()
        start = dt.datetime.combine(today - dt.timedelta(days=days - 1), dt.time()).astimezone()
        end = dt.datetime.combine(today + dt.timedelta(days=1), dt.time()).astimezone()
        with self.connect() as con:
            rows = [dict(r) for r in con.execute(
                "SELECT ev.*, e.name AS employer, p.title FROM events ev LEFT JOIN postings p ON p.id = ev.posting_id "
                "LEFT JOIN employers e ON e.id = p.employer_id WHERE ev.ts >= ? AND ev.ts < ? "
                "ORDER BY ev.ts DESC, ev.id DESC", (_utc_stamp(start), _utc_stamp(end)))]
        groups: dict[str, list[dict]] = {}
        for r in rows:
            when = dt.datetime.fromisoformat(r["ts"].replace("Z", "+00:00")).astimezone()
            day = when.date().isoformat()
            groups.setdefault(day, []).append({**r, "day": day, "time": when.strftime("%H:%M")})
        return list(groups.items())

    def wage(self, soc, area="") -> list[dict]:
        """DOL OFLC prevailing wages (levels I-IV) for a SOC code; area matches the area name or code."""
        soc = (soc or "").strip()
        if not soc:
            raise ValidationError("soc is required, e.g. <SOC>")
        area = (area or "").strip()
        like = "%" + area.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        with self.connect() as con:
            return [dict(r) for r in con.execute(
                "SELECT area, area_name, soc, level1, level2, level3, level4 FROM wages "
                "WHERE soc = ? AND (area_name LIKE ? ESCAPE '\\' OR area = ?) ORDER BY area_name LIMIT 200",
                (soc, like, area))]

    def replace_wages(self, socs, rows) -> int:
        """Replace the wage rows of these job codes with `rows` in one transaction; returns the number inserted."""
        socs = list(socs)
        rows = list(rows)
        with self.connect() as con:
            con.executemany("DELETE FROM wages WHERE soc = ?", [(s[:7],) for s in socs])
            con.executemany("INSERT OR REPLACE INTO wages (area, area_name, soc, level1, level2, level3, level4) "
                            "VALUES (?, ?, ?, ?, ?, ?, ?)", rows)
        return len(rows)

    def read_only_query(self, query) -> list[dict]:
        """Run a SELECT/WITH on a read-only connection (the CLI `sql` command)."""
        if not query.lstrip().lower().startswith(("select", "with")):
            raise ValidationError("read-only: only SELECT or WITH queries are allowed")
        con = sqlite3.connect(f"file:{self.db_path}?mode=ro", uri=True)
        con.row_factory = sqlite3.Row
        try:
            return [dict(r) for r in con.execute(query)]
        except sqlite3.Error as e:
            raise ValidationError(f"query failed: {e}") from None
        finally:
            con.close()

    def query_fixed(self, sql) -> list[dict]:
        """Run one of this codebase's own fixed SELECT statements (no user input). Used by the report."""
        with self.connect() as con:
            return [dict(r) for r in con.execute(sql)]
