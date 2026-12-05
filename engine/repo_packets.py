"""Application packets: the Repo methods behind `ct.py packet` and the packet endpoints (autofill-contract.md 3, 7, 8).

Composed into repo.Repo as PacketsMixin, so callers use REPO.save_packet(...), REPO.packet_view(...) and so on.
Import `repo` (not this module) first: repo.py imports this module just before it defines Repo.

  save_packet        create or update a posting's packet, freeze its resume, snapshot the JD    (contract 7, 8)
  packet_view        one packet with employer, title, parsed answers, last fill run and resume info
  packet_for_posting / packets_view / match_packets                                              (contract 3.2)
  frozen_resume / verify_frozen                                                                  (contract 3.3)
  mark_prefilled     record a fill report; repeatable                                            (contract 3.4)
  submit_packet      log the send from the frozen copy, once; mode manual or auto                (contract 3.5)
  abandon_packet
  approve_packet / revoke_packet   the user's auto-submit approval (Approvals page only)        (contract 7)
  claim_auto_submit  take one of today's auto-submit slots, under the daily cap; once per approval (contract 7)
  auto_used_today / last_pressed_at / automation_for / approval_digest / finish_packets

Every write runs in one BEGIN IMMEDIATE transaction with its event, and file copies come last inside it, so a failed
copy rolls the database back and two clicks at once cannot both log a send.
"""
from __future__ import annotations

import contextlib
import dataclasses
import datetime as dt
import hashlib
import json
import os
import pathlib
import re
import sqlite3

import autofill
import match_key as mk
import repo
from automation import AUTO_SUBMIT_ATS, Automation

MAX_RESUME_BYTES = 5 * 1024 * 1024        # PURA's MAX_FILE_SIZE (contract 8)
MAX_JD_BYTES = 2 * 1024 * 1024
MAX_RUNS = 20                             # fill-report runs kept per packet (contract 3.4)
OPEN_STATUSES = ("ready", "prefilled", "approved")
APPROVABLE = ("ready", "prefilled")
SAVE_STATUSES = ("draft", "ready")
ABANDONABLE = ("draft", "ready", "prefilled", "approved")
SUBMIT_MODES = ("manual", "auto")
_KEEP_ON_UPDATE = ("answers_json", "account_email", "applicant_count", "source", "notes", "jd_snapshot")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
# A posting with an applications row, or status applied / closed, is done: its packet is never approved, claimed or
# auto-submitted again, whatever the packet's own status says (a send logged by hand leaves it open; contract 7).
_POSTING_DONE = ("(p.status IN ('applied', 'closed') "
                 "OR EXISTS (SELECT 1 FROM applications a WHERE a.posting_id = p.id))")
# pressed_at: the latest auto_claims row of the packet. That log is append-only, so the press history outlives a revoke
# or a rebuild (both clear auto_claimed_at).
_PRESSED_AT = "SELECT MAX(c.claimed_at) FROM auto_claims c WHERE c.packet_id = pk.id"
_SELECT = (f"SELECT pk.*, e.name AS employer, p.title, ({_PRESSED_AT}) AS pressed_at FROM packets pk "
           "JOIN postings p ON p.id = pk.posting_id JOIN employers e ON e.id = p.employer_id")
_ORDER = " ORDER BY pk.prepared_at DESC, pk.id DESC"


def utc_now() -> str:
    """Now in UTC as 2026-11-29T21:04:05Z (contract 1)."""
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def local_day_bounds(now: dt.datetime) -> tuple[str, str]:
    """UTC stamps of local midnight of `now`'s local date and of the next local midnight (a naive `now` is local).
    Each midnight is converted with its own UTC offset, so a daylight-saving change is respected."""
    day = now.astimezone().date()
    midnight = dt.datetime.combine(day, dt.time())
    return repo._utc_stamp(midnight), repo._utc_stamp(midnight + dt.timedelta(days=1))


def local_stamp(stamp: str) -> str:
    """'2026-12-03T15:04:05Z' (UTC) -> '2026-12-03 10:04' in local time; anything else is returned as given."""
    try:
        return dt.datetime.fromisoformat(str(stamp).replace("Z", "+00:00")).astimezone().strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return str(stamp)


def pressed_note(packet: dict) -> str | None:
    """The warning for a packet PURA pressed Submit for that has no logged send (Approvals page, ct.py digest)."""
    if packet.get("status") == "submitted" or not packet.get("pressed_at"):
        return None
    return (f"PURA pressed Submit on {local_stamp(packet['pressed_at'])}; no confirmation logged. "
            "Check the employer's site before approving again.")


def _now(now) -> dt.datetime:
    return now if now is not None else dt.datetime.now().astimezone()


def _check_auto_on(automation: Automation):
    if not automation.auto_submit:
        why = (f"settings.yaml has a problem: {automation.problem}" if automation.problem
               else "turn it on in settings.yaml (automation.auto_submit: true)")
        raise repo.ConflictError(f"auto-submit is off; {why}", code="auto_submit_off")


def _check_auto_ats(row):
    if row["ats"] not in AUTO_SUBMIT_ATS:
        raise repo.ConflictError(f"packet #{row['id']} is on {row['ats']}; auto-submit works only on "
                                 f"{', '.join(AUTO_SUBMIT_ATS)}", code="auto_submit_ats")


def _not_approved(row) -> repo.ConflictError:
    return repo.ConflictError(f"packet #{row['id']} is {row['status']}, not approved", code="not_approved")


def _posting_done(con, posting_id) -> bool:
    row = con.execute(f"SELECT {_POSTING_DONE} FROM postings p WHERE p.id = ?", (posting_id,)).fetchone()
    return row is None or bool(row[0])


def _check_posting_open(con, row):
    """packet_closed when the packet's posting is done (_POSTING_DONE)."""
    if _posting_done(con, row["posting_id"]):
        raise repo.ConflictError(f"posting #{row['posting_id']} is already applied; PURA will not submit it again",
                                 code="packet_closed")


def _check_submit(row, mode):
    if row["status"] not in OPEN_STATUSES:
        raise _closed(row)
    if mode == "auto" and (row["status"] != "approved" or not row["auto_claimed_at"]):
        raise repo.ConflictError(f"packet #{row['id']} has no auto-submit claim ({row['status']}); "
                                 "claim it first or submit it by hand", code="not_claimed")


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _closed(row) -> repo.ConflictError:
    return repo.ConflictError(f"packet #{row['id']} is {row['status']}", code="packet_closed")


def _private_dir(path: pathlib.Path):
    """Create `path` (and parents) and make it 0700, even when it already existed."""
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(path, 0o700)


def _write_private(path: pathlib.Path, data: bytes):
    """Write `data` to `path` as a 0600 file (an existing file is truncated and tightened)."""
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as f:
        f.write(data)
    os.chmod(path, 0o600)


def _runs(row) -> list[dict]:
    return json.loads(row["fill_report_json"])["runs"] if row.get("fill_report_json") else []



def _same_host(apply_url: str, host: str) -> bool:
    try:
        return mk.host_of(apply_url) == host
    except ValueError:
        return False

class PacketsMixin:
    """Packet methods of repo.Repo. Relies on Repo's connect, _id, _coerce and its out/packets/jd/sent folders."""

    # ---- reads -------------------------------------------------------------------------------------------------
    def _packet_dict(self, row: dict) -> dict:
        name = pathlib.PurePath(row["resume_file"]).name
        frozen = self.packets_dir / str(row["id"]) / name
        runs = _runs(row)
        return {**row, "answers": json.loads(row["answers_json"]), "generic": row["ats"] in autofill.GENERIC_ATS,
                "runs": len(runs), "last_run": runs[-1] if runs else None,
                "resume": {"filename": name, "sha256": row["resume_sha256"],
                           "size": frozen.stat().st_size if frozen.is_file() else None,
                           "url": f"/api/v1/packets/{row['id']}/resume"}}

    def _packet_rows(self, where="", params=()) -> list[dict]:
        with self.connect() as con:
            rows = con.execute(_SELECT + (f" WHERE {where}" if where else "") + _ORDER, params).fetchall()
        return [self._packet_dict(dict(r)) for r in rows]

    def packet_view(self, packet_id) -> dict:
        rows = self._packet_rows("pk.id = ?", (self._id(packet_id),))
        if not rows:
            raise repo.NotFoundError(f"packets #{packet_id} not found")
        return rows[0]

    def packet_for_posting(self, posting_id) -> dict | None:
        rows = self._packet_rows("pk.posting_id = ?", (self._id(posting_id),))
        return rows[0] if rows else None

    def packets_view(self, status: str | None = None) -> list[dict]:
        """Packets (optionally of one status), newest prepared first."""
        if status in (None, ""):
            return self._packet_rows()
        return self._packet_rows("pk.status = ?", (self._coerce("packets", "status", status),))

    def match_packets(self, url: str) -> list[dict]:
        """Every packet whose match_key equals match_key(url), newest prepared first (any status)."""
        autofill.check_http_url(url)
        try:
            key = mk.match_key(url)
        except ValueError as e:
            raise repo.ValidationError(f"url: {e}") from None
        return self._packet_rows("pk.match_key = ?", (key,))

    def open_packets_on_site(self, url: str) -> list[dict]:
        """Open packets whose apply_url is on the tab's host, newest prepared first (contract 3.2, kit-1.5). Used only
        when no packet has the page's key, and served only after the user picks one: many employer sites put the
        application form on another address than the job page the packet was saved with (finding F2)."""
        autofill.check_http_url(url)
        try:
            host = mk.host_of(url)
        except ValueError as e:
            raise repo.ValidationError(f"url: {e}") from None
        marks = ", ".join("?" * len(OPEN_STATUSES))
        rows = self._packet_rows(f"pk.status IN ({marks})", OPEN_STATUSES)
        return [r for r in rows if _same_host(r["apply_url"], host)]

    def frozen_resume(self, packet: dict) -> pathlib.Path:
        name = (packet.get("resume") or {}).get("filename") or pathlib.PurePath(packet["resume_file"]).name
        return self.packets_dir / str(packet["id"]) / name

    def verify_frozen(self, packet: dict) -> tuple[pathlib.Path, str]:
        """(path, sha256) of the packet's frozen resume. NotFoundError resume_missing, ConflictError
        resume_sha_mismatch (contract 3.3)."""
        path = self.frozen_resume(packet)
        if not path.is_file():
            raise repo.NotFoundError(f"the frozen resume for packet #{packet['id']} is missing; rebuild the packet",
                                     code="resume_missing")
        found = _sha(path.read_bytes())
        if found != packet["resume_sha256"]:
            raise repo.sha_mismatch(packet["resume_sha256"], found)
        return path, found

    # ---- save (create or update) -------------------------------------------------------------------------------
    def save_packet(self, posting_id, resume, *, apply_url, ats=None, answers=None, jd=None, account_email=None,
                    applicant_count=None, source=None, notes=None, status="ready", actor="claude") -> dict:
        """Create or update the posting's packet (contract 7, 8). Returns packet_view."""
        posting_id = self._id(posting_id)
        if status not in SAVE_STATUSES:
            raise repo.ValidationError(f"status must be one of: {', '.join(SAVE_STATUSES)} (got '{status}')")
        src, data = self._resume_source(resume)
        jd_bytes = self._jd_source(jd, status)
        jd_name = f"{posting_id}-{repo.local_today()}.txt"
        values = {**self._packet_fields(apply_url, ats, answers, account_email, applicant_count, source, notes),
                  "resume_file": src.relative_to(self.out_dir.resolve().parent).as_posix(),
                  "resume_sha256": _sha(data), "status": status, "prepared_at": utc_now(),
                  "jd_snapshot": f"jd/{jd_name}" if jd_bytes is not None else None,
                  "approved_at": None, "auto_claimed_at": None}     # a rebuilt packet must be approved again
        try:
            with self.connect() as con:
                con.execute("BEGIN IMMEDIATE")
                packet_id = self._save_tx(con, posting_id, values, src.name, actor)
                if jd_bytes is not None:            # every fallible step before the frozen folder is touched
                    _private_dir(self.jd_dir)
                    _write_private(self.jd_dir / jd_name, jd_bytes)
                self._freeze(packet_id, src.name, data, values["resume_sha256"])    # last: os.replace into place
        except sqlite3.IntegrityError as e:
            raise repo.integrity_error(e) from None
        except OSError as e:
            raise repo.RepoError(f"could not write the packet files ({e.strerror or type(e).__name__}); "
                                 "nothing was saved and the earlier packet is unchanged") from None
        with contextlib.suppress(OSError):         # after commit: only now may the earlier resume go
            self._drop_older_pdfs(packet_id, src.name)
        return self.packet_view(packet_id)

    def _save_tx(self, con, posting_id, values, name, actor) -> int:
        old = self._check_can_save(con, posting_id)
        packet_id = self._write_packet(con, posting_id, old, values)
        repo.insert_event(con, "packet", f"packet {'updated' if old else 'created'}, {values['status']}: {name} "
                          f"sha256 {values['resume_sha256'][:12]} ({values['ats']}, key {values['match_key']})", actor,
                          posting_id=posting_id)
        if values["status"] == "ready":
            con.execute("UPDATE postings SET status = 'ready' WHERE id = ?", (posting_id,))
        return packet_id

    def _resume_source(self, resume) -> tuple[pathlib.Path, bytes]:
        """The built PDF: inside out/, .pdf, starts %PDF-, at most 5 MB (contract 8)."""
        if resume in (None, ""):
            raise repo.ValidationError("resume: give the built PDF in out/")
        out = self.out_dir.resolve()
        path = pathlib.Path(resume).resolve()
        if out not in path.parents:
            raise repo.ValidationError(f"resume must be a PDF inside {out} (got {resume})")
        if path.suffix.lower() != ".pdf":
            raise repo.ValidationError(f"resume must be a .pdf file (got {path.name})")
        if not path.is_file():
            raise repo.ValidationError(f"resume file not found: {resume}")
        if path.stat().st_size > MAX_RESUME_BYTES:
            raise repo.ValidationError(f"resume is larger than {MAX_RESUME_BYTES // (1024 * 1024)} MB")
        data = path.read_bytes()
        if not data.startswith(b"%PDF-"):
            raise repo.ValidationError(f"{path.name} is not a PDF (it does not start with %PDF-)")
        return path, data

    @staticmethod
    def _jd_source(jd, status) -> bytes | None:
        if jd in (None, ""):
            if status == "draft":
                return None
            raise repo.ValidationError("jd: a .txt snapshot of the job description is required (or use status draft)")
        path = pathlib.Path(jd)
        if path.suffix.lower() != ".txt" or not path.is_file():
            raise repo.ValidationError(f"jd must be an existing .txt file (got {jd})")
        if path.stat().st_size > MAX_JD_BYTES:
            raise repo.ValidationError(f"jd is larger than {MAX_JD_BYTES // (1024 * 1024)} MB")
        return path.read_bytes()

    def _packet_fields(self, apply_url, ats, answers, account_email, applicant_count, source, notes) -> dict:
        url = autofill.check_http_url(apply_url, "apply_url").strip()
        try:
            key = mk.match_key(url)
        except ValueError as e:
            raise repo.ValidationError(f"apply_url: {e}") from None
        if account_email not in (None, "") and not (len(str(account_email)) <= 254 and _EMAIL.match(str(account_email))):
            raise repo.ValidationError("account_email: expected an email address")
        count = self._coerce("packets", "applicant_count", applicant_count)
        if count is not None and count < 0:
            raise repo.ValidationError("applicant_count cannot be negative")
        return {"apply_url": url, "match_key": key, "ats": self._coerce("packets", "ats", ats or mk.detect_ats(url)),
                "answers_json": None if answers is None else json.dumps(autofill.validate_answers(answers)),
                "account_email": account_email or None, "applicant_count": count,
                "source": self._coerce("packets", "source", source), "notes": self._coerce("packets", "notes", notes)}

    @staticmethod
    def _check_can_save(con, posting_id):
        """The posting's current packet row (or None). Refuses a submitted packet, an existing application and a
        posting that is applied or closed (contract 7)."""
        post = con.execute("SELECT status FROM postings WHERE id = ?", (posting_id,)).fetchone()
        if post is None:
            raise repo.NotFoundError(f"postings #{posting_id} not found")
        old = con.execute("SELECT id, status FROM packets WHERE posting_id = ?", (posting_id,)).fetchone()
        if old is not None and old["status"] == "submitted":
            raise repo.ConflictError(f"packet #{old['id']} for posting #{posting_id} is submitted; it cannot change",
                                     code="packet_closed")
        app = con.execute("SELECT id FROM applications WHERE posting_id = ?", (posting_id,)).fetchone()
        if app is not None:
            raise repo.ConflictError(f"posting #{posting_id} already has application #{app['id']}; no packet needed")
        if post["status"] in ("applied", "closed"):
            raise repo.ConflictError(f"posting #{posting_id} is {post['status']}; no packet needed")
        return old

    @staticmethod
    def _write_packet(con, posting_id, old, values) -> int:
        if old is None:
            row = {"posting_id": posting_id, **{k: v for k, v in values.items() if v is not None}}
            if "answers_json" not in row:
                row["answers_json"] = json.dumps({"standard": {}, "custom": []})
            sql = f"INSERT INTO packets ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})"
            return con.execute(sql, list(row.values())).lastrowid
        # An update keeps earlier answers, contact, notes and JD when they are not given again; history stays.
        row = {k: v for k, v in values.items() if not (k in _KEEP_ON_UPDATE and v is None)}
        con.execute(f"UPDATE packets SET {', '.join(f'{k} = ?' for k in row)} WHERE id = ?", [*row.values(), old["id"]])
        return old["id"]

    def _freeze(self, packet_id, name, data, sha):
        """Write the resume to packets/<id>/<name> (folders 0700, file 0600) through a checked temp file and
        os.replace. Older PDFs are removed only after the commit (_drop_older_pdfs)."""
        _private_dir(self.packets_dir)
        folder = self.packets_dir / str(packet_id)
        _private_dir(folder)
        tmp = folder / f".{name}.tmp"
        try:
            _write_private(tmp, data)
            if _sha(tmp.read_bytes()) != sha:
                raise repo.ConflictError("the frozen copy did not match the source resume; try again")
            os.replace(tmp, folder / name)
        finally:
            tmp.unlink(missing_ok=True)

    def _drop_older_pdfs(self, packet_id, keep):
        for old in (self.packets_dir / str(packet_id)).iterdir():
            if old.name != keep and old.suffix.lower() == ".pdf":
                old.unlink()

    # ---- fill report, submit, abandon --------------------------------------------------------------------------
    @staticmethod
    def _row(con, packet_id) -> dict:
        row = con.execute("SELECT * FROM packets WHERE id = ?", (packet_id,)).fetchone()
        if row is None:
            raise repo.NotFoundError(f"packets #{packet_id} not found")
        return dict(row)

    def _open_row(self, con, packet_id) -> dict:
        row = self._row(con, packet_id)
        if row["status"] not in OPEN_STATUSES:
            raise _closed(row)
        return row

    def mark_prefilled(self, packet_id, report: dict, *, actor="extension") -> dict:
        """Record one fill run (contract 3.4): status prefilled (an approved packet stays approved), first
        prefilled_at kept, last 20 runs kept."""
        packet_id = self._id(packet_id)
        report = autofill.validate_report(report)
        now = utc_now()
        with self.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            row = self._open_row(con, packet_id)
            runs = (_runs(row) + [{"at": now, **report}])[-MAX_RUNS:]
            first = row["prefilled_at"] or now
            status = "approved" if row["status"] == "approved" else "prefilled"
            con.execute("UPDATE packets SET status = ?, prefilled_at = ?, fill_report_json = ? WHERE id = ?",
                        (status, first, json.dumps({"runs": runs}), packet_id))
            repo.insert_event(con, "prefilled", f"prefilled {len(report['filled'])} fields, "
                              f"{len(report['unmatched'])} left for you ({row['ats']})", actor,
                              posting_id=row["posting_id"])
        return {"packet_id": packet_id, "status": status, "prefilled_at": first, "runs": len(runs)}

    def submit_packet(self, packet_id, *, actor="extension", url=None, mode="manual") -> dict:
        """Log the send from the frozen copy (contract 3.5). A second call returns the first result with
        already_submitted true and writes nothing. mode "auto" needs an approved packet with a claim (not_claimed);
        "manual" works from every open status."""
        packet_id = self._id(packet_id)
        if mode not in SUBMIT_MODES:
            raise repo.ValidationError(f"mode must be one of: {', '.join(SUBMIT_MODES)} (got '{mode}')")
        if url is not None:
            autofill.check_http_url(url)
        pk = self.packet_view(packet_id)
        if pk["status"] == "submitted":
            return self._submitted(pk, already=True)
        _check_submit(pk, mode)
        path, sha = self.verify_frozen(pk)
        try:
            with self.connect() as con:
                con.execute("BEGIN IMMEDIATE")
                row = self._row(con, packet_id)
                if row["status"] != "submitted":           # a second click that raced the first one logs nothing
                    self._submit_tx(con, row, path, sha, actor, mode)
        except sqlite3.IntegrityError as e:
            raise repo.ConflictError(f"rejected: {e} (already applied? fix by hand)") from None
        return self._submitted(self.packet_view(packet_id), already=row["status"] == "submitted")

    def _submit_tx(self, con, row, path, sha, actor, mode):
        _check_submit(row, mode)
        app = con.execute("SELECT id FROM applications WHERE posting_id = ?", (row["posting_id"],)).fetchone()
        if app is not None:
            raise repo.ConflictError(f"posting #{row['posting_id']} already has application #{app['id']}; fix by hand",
                                     code="conflict")
        con.execute("UPDATE packets SET status = 'submitted', submitted_at = ?, submit_mode = ? WHERE id = ?",
                    (utc_now(), mode, row["id"]))
        self._log_send(con, row["posting_id"], path, actor, expect_sha=sha,
                       summary=f"submitted packet #{row['id']}: sent {path.name} (sha256 {sha[:12]})")

    def _submitted(self, pk: dict, *, already: bool) -> dict:
        with self.connect() as con:
            app = con.execute("SELECT id FROM applications WHERE posting_id = ?", (pk["posting_id"],)).fetchone()
        sha = pk["resume_sha256"]
        return {"packet_id": pk["id"], "posting_id": pk["posting_id"], "application_id": app["id"] if app else None,
                "status": "submitted", "submitted_at": pk["submitted_at"], "sha256": sha,
                "sent_copy": f"sent/{sha[:12]}_{pk['resume']['filename']}", "already_submitted": already}

    def abandon_packet(self, posting_id, reason="", *, actor="claude") -> dict:
        """draft | ready | prefilled | approved -> abandoned (posting unchanged), with a `packet` event."""
        posting_id = self._id(posting_id)
        reason = " ".join(str(reason or "").split())[:500]
        with self.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute("SELECT * FROM packets WHERE posting_id = ?", (posting_id,)).fetchone()
            if row is None:
                raise repo.NotFoundError(f"posting #{posting_id} has no packet")
            if row["status"] not in ABANDONABLE:
                raise _closed(row)
            notes = repo.append_note(row["notes"], f"abandoned {repo.local_today()}: {reason}") if reason else row["notes"]
            con.execute("UPDATE packets SET status = 'abandoned', notes = ? WHERE id = ?", (notes, row["id"]))
            repo.insert_event(con, "packet", "packet abandoned" + (f": {reason}" if reason else ""), actor,
                              posting_id=posting_id)
        return self.packet_view(row["id"])

    # ---- approval and auto-submit claims (Plan 5) ----------------------------------------------------------------
    def auto_used_today(self, now: dt.datetime | None = None, con=None) -> int:
        """Auto-submit slots claimed today (local day of `now`), counted from the append-only auto_claims table, so a
        slot stays used whatever became of the packet since (revoked, rebuilt, abandoned)."""
        if con is None:
            with self.connect() as own:
                return self.auto_used_today(now, own)
        start, end = local_day_bounds(_now(now))
        return con.execute("SELECT COUNT(*) FROM auto_claims WHERE claimed_at >= ? AND claimed_at < ?",
                           (start, end)).fetchone()[0]

    def last_pressed_at(self, packet_id) -> str | None:
        """When PURA last pressed Submit for this packet (its latest auto_claims row), on any approval; else None."""
        with self.connect() as con:
            row = con.execute("SELECT MAX(claimed_at) FROM auto_claims WHERE packet_id = ?",
                              (self._id(packet_id),)).fetchone()
        return row[0]

    def approve_packet(self, packet_id, *, automation: Automation, actor="user") -> dict:
        """ready | prefilled -> approved for auto-submit. Only the Approvals page calls this (actor user)."""
        packet_id = self._id(packet_id)
        with self.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            row = self._row(con, packet_id)
            _check_auto_on(automation)
            if row["status"] not in APPROVABLE:
                raise _closed(row)
            _check_posting_open(con, row)
            _check_auto_ats(row)
            self.verify_frozen(row)
            con.execute("UPDATE packets SET status = 'approved', approved_at = ? WHERE id = ?", (utc_now(), packet_id))
            repo.insert_event(con, "packet", "packet approved for auto-submit by the user", actor,
                              posting_id=row["posting_id"])
        return self.packet_view(packet_id)

    def revoke_packet(self, packet_id, *, actor="user") -> dict:
        """approved -> prefilled (when it was filled) or ready; the approval and any claim are cleared."""
        packet_id = self._id(packet_id)
        with self.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            row = self._row(con, packet_id)
            if row["status"] != "approved":
                raise _not_approved(row)
            back = "prefilled" if row["prefilled_at"] else "ready"
            con.execute("UPDATE packets SET status = ?, approved_at = NULL, auto_claimed_at = NULL WHERE id = ?",
                        (back, packet_id))
            repo.insert_event(con, "packet", "packet approval revoked", actor, posting_id=row["posting_id"])
        return self.packet_view(packet_id)

    def claim_auto_submit(self, packet_id, *, automation: Automation, now=None, actor="extension") -> dict:
        """Take one of today's auto-submit slots for an approved packet, in one transaction so two tabs cannot both
        take the last slot. A packet is pressed at most once per approval: one already claimed (on any day) answers
        `already_claimed`, writes nothing and uses no slot. Revoking or rebuilding clears the claim."""
        packet_id = self._id(packet_id)
        now = _now(now)
        with self.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            row = self._row(con, packet_id)
            self._check_claimable(con, row, automation)
            if row["auto_claimed_at"]:
                return self._claim_result(row, row["auto_claimed_at"], self.auto_used_today(now, con), automation,
                                          already=True)
            used = self.auto_used_today(now, con)
            if used >= automation.daily_cap:
                raise repo.ConflictError(f"daily cap reached: {used} of {automation.daily_cap} used today",
                                         code="daily_cap")
            stamp = repo._utc_stamp(now)
            con.execute("UPDATE packets SET auto_claimed_at = ? WHERE id = ?", (stamp, packet_id))
            con.execute("INSERT INTO auto_claims (packet_id, claimed_at) VALUES (?, ?)", (packet_id, stamp))
            repo.insert_event(con, "packet", f"auto-submit claimed: {used + 1} of {automation.daily_cap} today "
                              f"({row['ats']})", actor, posting_id=row["posting_id"])
        return self._claim_result(row, stamp, used + 1, automation, already=False)

    def _check_claimable(self, con, row, automation):
        _check_auto_on(automation)
        if row["status"] != "approved":
            raise _not_approved(row)
        _check_posting_open(con, row)
        _check_auto_ats(row)
        self.verify_frozen(row)

    @staticmethod
    def _claim_result(row, claimed_at, used, automation, *, already) -> dict:
        return {"packet_id": row["id"], "claimed_at": claimed_at, "used_today": used,
                "daily_cap": automation.daily_cap, "already_claimed": already}

    def automation_for(self, packet: dict, automation: Automation, now=None) -> dict:
        """Whether the extension may auto-submit this packet now (it still has to claim). A packet already claimed
        under this approval is never eligible again: PURA presses Submit at most once per approval. Nor is one whose
        posting is done (a send logged by hand)."""
        now = _now(now)
        with self.connect() as con:
            used = self.auto_used_today(now, con)
            done = _posting_done(con, packet["posting_id"])
        eligible = (automation.auto_submit and packet["status"] == "approved" and packet["ats"] in AUTO_SUBMIT_ATS
                    and not packet.get("auto_claimed_at") and used < automation.daily_cap
                    and not done)
        return {"auto_submit": automation.auto_submit, "daily_cap": automation.daily_cap, "used_today": used,
                "eligible": bool(eligible)}

    def approval_digest(self, automation: Automation, now=None) -> dict:
        """What the Approvals page shows: approved packets, open ones that could be approved, and fill-only ones.
        A packet whose posting is done (a send logged by hand, or applied / closed) is listed nowhere. Each row has
        `pressed_note`, the warning when PURA pressed Submit for it before (else None)."""
        used = self.auto_used_today(now)
        rows = [{**r, "pressed_note": pressed_note(r)} for r in self._packet_rows(
            f"pk.status IN ({', '.join('?' * len(OPEN_STATUSES))}) AND NOT {_POSTING_DONE}", OPEN_STATUSES)]
        waiting = [r for r in rows if r["status"] in APPROVABLE]
        return {"automation": dataclasses.asdict(automation), "used_today": used,
                "remaining": max(0, automation.daily_cap - used),
                "approved": [r for r in rows if r["status"] == "approved"],
                "approvable": [r for r in waiting if r["ats"] in AUTO_SUBMIT_ATS],
                "fill_only": [r for r in waiting if r["ats"] not in AUTO_SUBMIT_ATS]}

    def finish_packets(self) -> list[dict]:
        """Packets filled in a tab but not yet sent: prefilled, or approved and already filled."""
        return self._packet_rows("pk.status = 'prefilled' "
                                 "OR (pk.status = 'approved' AND pk.prefilled_at IS NOT NULL)")
