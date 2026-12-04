#!/usr/bin/env python3
"""Career tracker CLI over a local SQLite file. Standard library only.

  python3 engine/ct.py init                          create the database (safe to re-run)
  python3 engine/ct.py add employers name="<employer>" verdict=SPONSORS track=1 priority=1
  python3 engine/ct.py set applications 3 stage=loop next_date=YYYY-MM-DD
  python3 engine/ct.py ls postings status=found      list rows, optional equality filters
  python3 engine/ct.py due --days 7                  overdue and upcoming tasks, follow-ups
  python3 engine/ct.py sent 4 out/pdf/<resume>.pdf   log a send: creates the application row with the file hash
  python3 engine/ct.py report                        write me/dashboard.md and dashboard.html
  python3 engine/ct.py wage <SOC> <area>             H-1B wage levels I-IV for a SOC code and area name, after
                                                      a first line naming the pack's wage source (ALC or ACWIA)
  python3 engine/ct.py wages-load [FOLDER]           load OFLC wages for the pack's job codes (default me/data/oflc)
  python3 engine/ct.py sql "SELECT ..."              read-only query
  python3 engine/ct.py log [--days N]                activity log by local day (default 7, max 90)
  python3 engine/ct.py note "<text>" [--posting N]   add a note to the activity log
  python3 engine/ct.py packet 36 out/pdf/<resume>.pdf --url URL --jd jd.txt [--answers a.json] [--ats A]
        [--account-email E] [--applicants N] [--source S] [--notes T] [--status draft|ready]
                                                      create or update the posting's application packet
  python3 engine/ct.py packet 36 show | submitted | abandon [--reason T] | revoke
  python3 engine/ct.py digest                        approved, waiting and fill-only packets, and today's auto-submit count
  python3 engine/ct.py lint FILE                     run the pack's lints on a .txt or .pdf (rule:line: text per hit)
  python3 engine/ct.py pack check [PATH]             check me/pack.yaml (or PATH) and show what it says
  python3 engine/ct.py pack show [PATH]              the pack's vocabulary, credentials, sites and visa notes
  python3 engine/ct.py autofill-token [--rotate | --show]  scoped token for the autofill extension (me/.autofill_token)
  python3 engine/ct.py doctor                        check Python, packages, Chrome or Edge, and poppler
  python3 engine/ct.py mira check [--code]           check Mira: extension build, tracker, token, connection, profile
  python3 engine/ct.py data check                    are the downloaded DOL files in me/data/ and loaded?
  python3 engine/ct.py resume-text FILE              print a PDF, DOCX or text resume as text

Database path: $CT_DB, else me/tracker.db next to this file. Packet, JD and built-resume folders:
$CT_PACKETS_DIR, $CT_JD_DIR, $CT_OUT_DIR, else packets, jd and out/. Autofill token and profile:
$CT_AUTOFILL_TOKEN_FILE, $CT_PROFILE, else me/.autofill_token and content/profile.yaml.
"""
import argparse
import datetime as dt
import functools
import json
import html
import os
import pathlib
import sys

import automation as automation_mod
import repo as repo_mod
import mira  # noqa: E402
import paths  # noqa: E402
import pack as pack_mod  # noqa: E402
import person  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent
DB = pathlib.Path(os.environ.get("CT_DB") or paths.db())
TABLES = repo_mod.TABLES
OPEN_STAGES = repo_mod.OPEN_STAGES
AUTOFILL_TOKEN_FILE = pathlib.Path(os.environ.get("CT_AUTOFILL_TOKEN_FILE") or paths.autofill_token())
PROFILE = pathlib.Path(os.environ.get("CT_PROFILE") or paths.profile())
REPO = repo_mod.Repo(DB, sent_dir=paths.sent(), packets_dir=os.environ.get("CT_PACKETS_DIR") or None,
                     jd_dir=os.environ.get("CT_JD_DIR") or None, out_dir=os.environ.get("CT_OUT_DIR") or None)


def cli_errors(fn):
    """Turn repository errors into a SystemExit with the message, which is how the CLI reports problems."""
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except repo_mod.RepoError as e:
            raise SystemExit(str(e)) from None
    return wrapper


def connect():
    """A configured connection (WAL, foreign keys) the caller owns. Used by sweep.py and seed.py."""
    return REPO.raw_connection()


def tighten_profile():
    """profile.yaml holds personal contact details: 0600 whenever the CLI touches it."""
    if PROFILE.exists() and PROFILE.stat().st_mode & 0o077:
        os.chmod(PROFILE, 0o600)


def init():
    """Create or update the database, then load the user's role tracks from settings.yaml (if setup has run)."""
    tighten_profile()
    msg = REPO.init()
    try:
        me = person.load()
    except (person.MissingSettings, person.SettingsError) as e:
        return f"{msg}; no tracks loaded ({e})"
    REPO.sync_tracks(me.tracks)
    return f"{msg}; {len(me.tracks)} track(s) from settings.yaml"


SHOW_TOKEN = "python3 engine/ct.py autofill-token --show"
SEE_TOKEN = f"see it with: {SHOW_TOKEN} (in your own terminal)"


def autofill_token(argv) -> str:
    """`ct.py autofill-token [--rotate | --show]`: the scoped token for the autofill extension (contract 1). It opens
    the five autofill endpoints only. Printed only by --show, and only into a real terminal, so it stays out of chats."""
    if argv not in ([], ["--rotate"], ["--show"]):
        raise SystemExit("usage: ct.py autofill-token [--rotate | --show]")
    if argv == ["--show"]:
        if not sys.stdout.isatty():
            print("run this in your own terminal window, not through Claude, so the token stays out of "
                  f"the chat: {SHOW_TOKEN}", file=sys.stderr)
            raise SystemExit(2)
        token = mira.read_token(AUTOFILL_TOKEN_FILE)
        if token is None:
            raise SystemExit("there is no token yet; create it with: python3 engine/ct.py autofill-token")
        return token
    tighten_profile()
    if AUTOFILL_TOKEN_FILE.exists() and not argv:
        os.chmod(AUTOFILL_TOKEN_FILE, 0o600)
        return f"{AUTOFILL_TOKEN_FILE.name} already exists and was kept (pass --rotate to replace it); {SEE_TOKEN}"
    from web import security           # Flask is only needed for this command
    security.write_token(AUTOFILL_TOKEN_FILE)
    return (f"wrote {AUTOFILL_TOKEN_FILE.name} (0600): a token for the autofill endpoints only. Paste it into the "
            f"extension's settings; {SEE_TOKEN}" + (". The old token stopped working." if argv else ""))


@cli_errors
def columns(table):
    return REPO.columns(table)


def parse_pairs(pairs):
    out = {}
    for p in pairs:
        if "=" not in p:
            raise SystemExit(f"expected key=value, got '{p}'")
        k, v = p.split("=", 1)
        out[k] = v
    if not out:
        raise SystemExit("no key=value pairs given")
    return out


@cli_errors
def add(table, pairs):
    row = REPO.create(table, parse_pairs(pairs))
    return f"{table} #{row['id']} added"


@cli_errors
def set_(table, row_id, pairs):
    REPO.update(table, row_id, parse_pairs(pairs))
    return f"{table} #{row_id} updated"


def rows_to_text(rows):
    if not rows:
        return "(no rows)"
    keys = list(rows[0].keys())
    widths = {k: min(40, max(len(k), *(len(str(r[k] or "")) for r in rows))) for k in keys}
    line = lambda vals: "  ".join(str(v or "")[:40].ljust(widths[k]) for k, v in zip(keys, vals))
    return "\n".join([line(keys), line(["-" * widths[k] for k in keys])] + [line([r[k] for k in keys]) for r in rows])


@cli_errors
def ls(table, pairs):
    REPO.columns(table)  # validates the table name first, so 'ls nope' fails even with no filters
    return rows_to_text(REPO.list(table, parse_pairs(pairs) if pairs else None))


def due_rows(con_unused, days):
    """Kept for compatibility; the query lives in repo.Repo.due."""
    return REPO.due(days)


@cli_errors
def due(days):
    return rows_to_text(REPO.due(days))


@cli_errors
def sent(posting_id, resume_path):
    res = REPO.log_send(posting_id, resume_path)
    return f"applications #{res['application_id']} logged, sha256 {res['sha256'][:12]}, copy in sent/"


@cli_errors
def wage(soc, area_text):
    """The wage rows, after a `source: ...` line naming the pack's wage file (left out when no pack loads), so a
    cap-subject check can see when the levels are ACWIA ones."""
    rows = REPO.wage(soc, area_text)
    table = rows_to_text([{k: r[k] for k in ("area_name", "soc", "level1", "level2", "level3", "level4")}
                          for r in rows])
    try:
        source = pack_mod.load().wage_source
    except (pack_mod.MissingPack, pack_mod.PackError):
        return table
    return f"source: {_wage_source_label(source)}\n{table}"


@cli_errors
def sql(query):
    return rows_to_text(REPO.read_only_query(query))


@cli_errors
def log(argv):
    """`ct.py log [--days N]`: YYYY-MM-DD headings, then `HH:MM  kind  actor  summary` lines."""
    if argv and (argv[0] != "--days" or len(argv) != 2):
        raise SystemExit("usage: ct.py log [--days N]")
    groups = REPO.events_by_day(argv[1] if argv else 7)
    lines = []
    for day, rows in groups:
        lines.append(day)
        lines += [f"{r['time']}  {r['kind']}  {r['actor']}  {r['summary']}" for r in rows]
    return "\n".join(lines) or "(no events)"


@cli_errors
def note(argv):
    """`ct.py note "<text>" [--posting N]`: append a note event."""
    words, posting_id, rest = [], None, list(argv)
    while rest:
        item = rest.pop(0)
        if item == "--posting" and rest:
            posting_id = rest.pop(0)
        else:
            words.append(item)
    if not " ".join(words).strip():
        raise SystemExit('usage: ct.py note "<text>" [--posting N]')
    row = REPO.log_event("note", " ".join(words), posting_id=posting_id)
    return f"events #{row['id']} noted"



def _packet_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="ct.py packet", description="create or update a posting's application packet")
    ap.add_argument("posting_id")
    ap.add_argument("resume", help="the built PDF in out/")
    ap.add_argument("--url", required=True, help="the application page URL")
    ap.add_argument("--ats")
    ap.add_argument("--answers", help="JSON file: {\"standard\": {...}, \"custom\": [...]}")
    ap.add_argument("--jd", help=".txt snapshot of the job description (required unless --status draft)")
    ap.add_argument("--account-email", dest="account_email")
    ap.add_argument("--applicants", dest="applicant_count")
    ap.add_argument("--source")
    ap.add_argument("--notes")
    ap.add_argument("--status", default="ready", choices=("draft", "ready"))
    return ap


def _read_answers(path):
    if path is None:
        return None
    try:
        return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as e:
        raise SystemExit(f"cannot read --answers {path}: {type(e).__name__}") from None
    except json.JSONDecodeError as e:
        raise SystemExit(f"--answers {path} is not valid JSON: {e}") from None


def _packet_show(pk) -> str:
    lines = [f"packets #{pk['id']} for posting #{pk['posting_id']}: {pk['employer']}, {pk['title']}",
             f"status {pk['status']}, ats {pk['ats']}{' (generic fill: check every field)' if pk['generic'] else ''}",
             f"apply url {pk['apply_url']}", f"match key {pk['match_key']}",
             f"resume {pk['resume']['filename']} sha256 {pk['resume_sha256']} (from {pk['resume_file']})",
             f"JD {pk['jd_snapshot'] or 'none'}", f"prepared {pk['prepared_at']}, prefilled {pk['prefilled_at'] or '-'}, "
             f"submitted {pk['submitted_at'] or '-'}, fill runs {pk['runs']}",
             f"answers {json.dumps(pk['answers'], ensure_ascii=False)}"]
    if pk["account_email"]:
        lines.append(f"sign in with {pk['account_email']}")
    if pk["last_run"]:
        left = ", ".join(u["label"] for u in pk["last_run"]["unmatched"]) or "none"
        lines.append(f"last fill {pk['last_run']['at']}: fill these yourself: {left}")
    return "\n".join(lines)


APPROVALS_URL = "http://127.0.0.1:5057/approvals"
APPROVE_REFUSAL = f"approve packets on the tracker's Approvals page ({APPROVALS_URL}); Claude cannot approve"


def _packet_action(posting_id, action, rest) -> str:
    if action == "approve":                 # before any lookup: no CLI path approves a packet
        print(APPROVE_REFUSAL, file=sys.stderr)
        raise SystemExit(2)
    pk = REPO.packet_for_posting(posting_id)
    if pk is None:
        raise SystemExit(f"posting #{posting_id} has no packet; create one with: ct.py packet {posting_id} <pdf> --url URL")
    if action == "show" and not rest:
        return _packet_show(pk)
    if action == "submitted" and not rest:
        res = REPO.submit_packet(pk["id"], actor="claude")
        if res["already_submitted"]:
            return f"packets #{pk['id']} was already submitted: applications #{res['application_id']}"
        return (f"packets #{pk['id']} submitted: applications #{res['application_id']} logged, "
                f"sha256 {res['sha256'][:12]}, copy {res['sent_copy']}")
    if action == "abandon" and rest[:1] in ([], ["--reason"]) and len(rest) in (0, 2):
        REPO.abandon_packet(posting_id, rest[1] if rest else "", actor="claude")
        return f"packets #{pk['id']} abandoned"
    if action == "revoke" and not rest:
        REPO.revoke_packet(pk["id"], actor="claude")
        return f"packets #{pk['id']} approval revoked"
    raise SystemExit("usage: ct.py packet <posting_id> show | submitted | abandon [--reason T] | revoke")


def _digest_group(title, packets, note="") -> list[str]:
    lines = ["", f"{title} ({len(packets)}){note}"]
    for pk in packets:
        left = ", ".join(u["label"] for u in pk["last_run"]["unmatched"]) if pk["last_run"] else "not filled yet"
        lines.append(f"  posting #{pk['posting_id']} {pk['employer']}: {pk['title']} ({pk['ats']}), "
                     f"resume {pk['resume']['filename']} {pk['resume_sha256'][:12]}, unmatched: {left or 'none'}")
        if pk.get("pressed_note"):
            lines.append(f"    {pk['pressed_note']}")
    return lines


@cli_errors
def digest(argv=()) -> str:
    """`ct.py digest`: what waits for the user's approval. Read-only; approving happens on the Approvals page."""
    auto = automation_mod.load(paths.settings())
    d = REPO.approval_digest(auto)
    if auto.problem:
        head = f"Auto-submit is off: {auto.problem}"
    elif not auto.auto_submit:
        head = "Auto-submit is off. Turn it on with /setup automation."
    else:
        head = f"Auto-submit is on: {d['used_today']} of {auto.daily_cap} used today"
    lines = [head, f"Logins: your password manager ({auto.password_manager}) fills them; Mira never types a password."]
    lines += _digest_group("Approved", d["approved"])
    lines += _digest_group("Waiting for approval", d["approvable"])
    lines += _digest_group("Fill only", d["fill_only"], " - you submit these yourself")
    lines += ["", f"Approve on the tracker's Approvals page: {APPROVALS_URL}"]
    return "\n".join(lines)


@cli_errors
def packet(argv) -> str:
    """`ct.py packet ...`: create/update (with a PDF), or show / submitted / abandon an existing packet."""
    if len(argv) >= 2 and argv[1] in ("show", "submitted", "abandon", "revoke", "approve"):
        return _packet_action(argv[0], argv[1], list(argv[2:]))
    a = _packet_parser().parse_args(argv)
    pk = REPO.save_packet(a.posting_id, a.resume, apply_url=a.url, ats=a.ats, answers=_read_answers(a.answers),
                          jd=a.jd, account_email=a.account_email, applicant_count=a.applicant_count,
                          source=a.source, notes=a.notes, status=a.status, actor="claude")
    return (f"packets #{pk['id']} {pk['status']} for posting #{pk['posting_id']} ({pk['ats']}, key {pk['match_key']}), "
            f"resume sha256 {pk['resume_sha256'][:12]}, JD {pk['jd_snapshot'] or 'none'}")

REPORT_QUERIES = [
    ("Due in the next 14 days", None),
    ("Pipeline by stage", "SELECT stage, COUNT(*) AS n FROM applications GROUP BY stage ORDER BY n DESC"),
    ("Open applications", "SELECT a.id, e.name AS employer, p.title, a.stage, a.wage_level, a.sponsor_confirmed, "
                          "a.next_action, a.next_date FROM applications a JOIN postings p ON p.id = a.posting_id "
                          "JOIN employers e ON e.id = p.employer_id WHERE a.stage IN "
                          "('applied','recruiter_screen','hm_screen','loop','offer') ORDER BY a.next_date"),
    ("Postings not yet applied", "SELECT p.id, e.name AS employer, p.title, p.fit, p.status, p.variant FROM postings p "
                                 "JOIN employers e ON e.id = p.employer_id WHERE p.status IN ('found','tailoring','ready') "
                                 "ORDER BY p.fit DESC"),
    ("Target employers", "SELECT name, track, priority, verdict, h1b_count, restrictions FROM employers "
                         "WHERE verdict != 'AVOID' ORDER BY priority, track, name"),
    ("Referral pipeline", "SELECT c.name, e.name AS employer, c.relation, c.status, c.next_date FROM contacts c "
                          "LEFT JOIN employers e ON e.id = c.employer_id ORDER BY c.status, c.next_date"),
    ("Claims not yet verified", "SELECT id, claim, value, status, source FROM claims WHERE status IN ('pending','candidate_stated')"),
    ("Story bank", "SELECT id, title, status, competencies, gaps FROM stories ORDER BY status, id"),
    ("Open tasks", "SELECT id, due, title, owner, status FROM tasks WHERE status NOT IN ('done','dropped') ORDER BY due"),
]


def report():
    sections = [(t, REPO.due(14) if q is None else REPO.query_fixed(q)) for t, q in REPORT_QUERIES]
    stamp = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    md = [f"# Career tracker dashboard\n\nGenerated {stamp} from me/tracker.db. Do not edit; run `python3 engine/ct.py report`.\n"]
    page = [f"<h1>Career tracker</h1><p class='meta'>Generated {stamp} from me/tracker.db</p>"]
    for title, rows in sections:
        md.append(f"## {title}\n")
        page.append(f"<h2>{html.escape(title)} <span class='n'>{len(rows)}</span></h2>")
        if not rows:
            md.append("_none_\n")
            page.append("<p class='empty'>none</p>")
            continue
        keys = list(rows[0].keys())
        md.append("| " + " | ".join(keys) + " |\n| " + " | ".join("---" for _ in keys) + " |")
        md += ["| " + " | ".join(str(r[k] if r[k] is not None else "").replace("|", "/") for k in keys) + " |" for r in rows]
        md.append("")
        head = "".join(f"<th>{html.escape(k)}</th>" for k in keys)
        body = "".join("<tr>" + "".join(f"<td>{html.escape(str(r[k] if r[k] is not None else ''))}</td>" for k in keys)
                       + "</tr>" for r in rows)
        page.append(f"<div class='wrap'><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>")
    (DB.parent / "dashboard.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    css = (":root{--bg:#fbfbfa;--fg:#1d1d1f;--mut:#6b6b70;--line:#e3e3e0;--acc:#1f3a5f}"
           "@media (prefers-color-scheme:dark){:root{--bg:#161618;--fg:#ececee;--mut:#9a9aa0;--line:#2c2c30;--acc:#8fb3e0}}"
           "body{margin:0 auto;max-width:1200px;padding:24px 16px;background:var(--bg);color:var(--fg);"
           "font:14px/1.45 system-ui,sans-serif}h1{margin:0;color:var(--acc)}h2{margin:28px 0 8px;font-size:16px}"
           ".n{color:var(--mut);font-weight:400}.meta,.empty{color:var(--mut)}.wrap{overflow-x:auto}"
           "table{border-collapse:collapse;width:100%}th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--line);"
           "vertical-align:top}th{color:var(--mut);font-weight:600;font-size:12px;text-transform:uppercase}")
    (DB.parent / "dashboard.html").write_text(
        f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,"
        f"initial-scale=1'><title>Career Tracker</title><style>{css}</style></head><body>{''.join(page)}</body></html>",
        encoding="utf-8")
    msg = "wrote me/dashboard.md and me/dashboard.html"
    page_builder = HERE / "playbook_page.py"
    if page_builder.exists() and paths.skill_dir().is_dir() and DB == paths.db():  # the user's own database only
        import subprocess
        done = subprocess.run([sys.executable, str(page_builder)], capture_output=True, text=True)
        msg += "; " + (done.stdout.strip() or f"playbook page failed: {done.stderr.strip()[-200:]}")
    return msg


def _load_pack_or_exit(rest):
    path = pathlib.Path(rest[0]) if rest else paths.pack()
    try:
        return pack_mod.load(path)
    except (pack_mod.MissingPack, pack_mod.PackError) as e:
        raise SystemExit(str(e)) from None


def pack_check(rest):
    p = _load_pack_or_exit(rest)
    pages = p.resume.max_pages if p.resume.max_pages is not None else "no cap"
    lines = [f"Pack: {p.name} ({p.sector})", f"Job codes: {', '.join(p.socs)}",
             f"Accepted levels: {', '.join(p.level_rule.accept_levels)}", f"Page cap: {pages}",
             f"Wage source: {_wage_source_label(p.wage_source)}"]
    if p.visa_notes.h1b_fit == "rare":
        lines.append("WARNING: this profession is rarely sponsored for H-1B (visa_notes.h1b_fit: rare). "
                     "Read visa_notes before going further.")
    lines.append("OK")
    return "\n".join(lines)


def _items(values) -> list[str]:
    return [f"  - {v}" for v in values] or ["  (none)"]


def pack_show(rest):
    """`ct.py pack show [PATH]`: the fields the career skill reads, as plain text sections."""
    p = _load_pack_or_exit(rest)
    vocab = [f"  {key}: {', '.join(map(str, v)) if isinstance(v, (list, tuple)) else v}"
             for key, v in p.vocabulary.items()] or ["  (none)"]
    creds = [f"  - {c['name']} ({'required' if c.get('required') else 'optional'})"
             + (f": {c['note']}" if c.get("note") else "") for c in p.credentials] or ["  (none)"]
    sites = [f"  - {s.name}: {s.url}" + (f" ({s.note})" if s.note else "") for s in p.sites] or ["  (none)"]
    v = p.visa_notes
    visa = [f"  H-1B fit: {v.h1b_fit}", f"  Specialty occupation: {v.specialty_occupation or '(not stated)'}",
            f"  Cap-exempt: {v.cap_exempt or '(not stated)'}", "  Pitfalls:"]
    visa += [f"    - {x}" for x in v.pitfalls] or ["    (none)"]
    lines = [f"Pack: {p.name} ({p.sector})", "", "Vocabulary", *vocab, "", "Credentials", *creds, "", "Sites", *sites,
             "", "Visa notes", *visa, "", "Packet documents", *_items(p.packet_documents), "",
             "Wage source", f"  {_wage_source_label(p.wage_source)}"]
    return "\n".join(lines)


@cli_errors
def lint_file(rest):
    """`ct.py lint FILE`: the pack's lints over a .txt (or a .pdf, read through pdftotext -layout)."""
    import subprocess
    import tempfile
    from build import lint as lint_mod
    if len(rest) != 1:
        raise SystemExit("usage: ct.py lint FILE")
    path = pathlib.Path(rest[0])
    if not path.is_file():
        raise SystemExit(f"{path} not found")
    try:
        rules = pack_mod.load().resume
    except (pack_mod.MissingPack, pack_mod.PackError) as e:
        raise SystemExit(str(e)) from None
    if path.suffix.lower() == ".pdf":
        with tempfile.TemporaryDirectory(prefix="ct lint ") as tmp:
            out = pathlib.Path(tmp) / "resume.txt"
            try:
                subprocess.run(["pdftotext", "-layout", str(path), str(out)], check=True, capture_output=True)
            except (OSError, subprocess.CalledProcessError) as e:
                raise SystemExit(f"could not read {path.name} with pdftotext: {e}") from None
            text = out.read_text(encoding="utf-8", errors="replace")
    else:
        text = path.read_text(encoding="utf-8", errors="replace")
    hits = lint_mod.run(text, rules.lints, rules.custom_lints)
    if not hits:
        return "lint: none"
    raise SystemExit("\n".join(f"{h.rule}:{h.line_no}: {h.line}" for h in hits))


def _wage_source_label(source: str) -> str:
    import wages_load as loader
    return f"{source.upper()} ({loader.SOURCE_FILES[source]})"


@cli_errors
def wages_load(rest):
    """`ct.py wages-load [FOLDER]`: read ALC_Export.csv and Geography.csv from FOLDER for the pack's job codes."""
    import wages_load as loader
    if len(rest) > 1:
        raise SystemExit("usage: ct.py wages-load [FOLDER]")
    folder = pathlib.Path(rest[0]) if rest else paths.data() / "oflc"
    try:
        pk = pack_mod.load()
        socs = pk.socs
        rows = loader.read_oflc(folder, socs, pk.wage_source)
    except (pack_mod.MissingPack, pack_mod.PackError, FileNotFoundError, ValueError) as e:
        raise SystemExit(str(e)) from None
    REPO.replace_wages(socs, rows)
    lines = [f"source: {_wage_source_label(pk.wage_source)}"]
    for soc in socs:
        n = sum(1 for r in rows if r[2] == soc[:7])
        lines.append(f"loaded {n} areas for SOC {soc[:7]}" if n else f"no rows for SOC {soc[:7]}: check the code")
    return "\n".join(lines)


def doctor():
    """`ct.py doctor`: one line per dependency; exit 1 with the lines when any is missing. Needs no database."""
    import deps
    rows = deps.check()
    text = deps.format_rows(rows)
    if not all(r.ok for r in rows):
        raise SystemExit(text)
    return text


def mira_check(rest):
    """`ct.py mira check [--code]`: read-only; exit 1 with the rows when any is not ok. Needs no database."""
    import deps
    if rest not in ([], ["--code"]):
        raise SystemExit("usage: python3 engine/ct.py mira check [--code]")
    home = paths.home()
    rows = mira.check(home, code=bool(rest))
    lines = [deps.format_rows(rows)]
    import yaml
    choice, problem = None, None
    try:
        saved = yaml.safe_load((home / "settings.yaml").read_text(encoding="utf-8"))
    except FileNotFoundError:
        saved = None
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as e:
        saved, problem = None, type(e).__name__
    if problem is None and saved is not None:
        if not isinstance(saved, dict):
            problem = "settings.yaml is not a mapping"
        else:
            choice = saved.get("mira")
            if choice is not None and not isinstance(choice, dict):
                choice, problem = None, "the mira value is not a mapping"
            elif isinstance(choice, dict) and not isinstance(choice.get("switches") or {}, dict):
                choice, problem = None, "switches is not a mapping"
    if problem:
        lines.append(f"settings.yaml: the mira section could not be read ({problem}); run /setup mira")
    elif choice:
        lines += mira.switch_lines(choice)
    text = "\n".join(lines)
    if not all(r.ok for r in rows):
        raise SystemExit(text)
    return text


def data_check():
    """`ct.py data check`: one line per DOL data item; exit 1 with the lines when any is missing. Needs no database."""
    import datacheck
    import deps
    home = paths.home()
    try:
        pk = pack_mod.load(home / "pack.yaml", paths.sectors_dir())
    except (pack_mod.MissingPack, pack_mod.PackError):
        pk = None
    rows = datacheck.check(home, pk)
    text = deps.format_rows(rows)
    if not all(r.ok for r in rows):
        raise SystemExit(text)
    return text


def resume_text_cmd(rest):
    """`ct.py resume-text FILE`: the resume as text, so any OS can read a DOCX or PDF."""
    import resume_text
    if len(rest) != 1:
        raise SystemExit("usage: python3 engine/ct.py resume-text FILE")
    try:
        return resume_text.text_of(pathlib.Path(rest[0]))
    except (ValueError, RuntimeError, OSError) as e:
        raise SystemExit(str(e))
    except Exception as e:  # unreadable DOCX and the like
        raise SystemExit(f"{pathlib.Path(rest[0]).name}: could not read it ({e})")


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        return __doc__
    cmd, rest = argv[0], argv[1:]
    if cmd == "init":
        return init()
    if cmd == "autofill-token":
        return autofill_token(rest)
    if cmd == "pack" and rest[:1] == ["check"]:
        return pack_check(rest[1:])
    if cmd == "pack" and rest[:1] == ["show"]:
        return pack_show(rest[1:])
    if cmd == "lint":
        return lint_file(rest)
    if cmd == "doctor":
        return doctor()
    if cmd == "mira" and rest[:1] == ["check"]:
        return mira_check(rest[1:])
    if cmd == "data" and rest[:1] == ["check"]:
        return data_check()
    if cmd == "resume-text":
        return resume_text_cmd(rest)
    if not DB.exists():
        raise SystemExit(f"{DB} not found; run: python3 engine/ct.py init")
    if cmd == "add" and rest:
        return add(rest[0], rest[1:])
    if cmd == "set" and len(rest) >= 2:
        return set_(rest[0], rest[1], rest[2:])
    if cmd == "ls" and rest:
        return ls(rest[0], rest[1:])
    if cmd == "due":
        return due(int(rest[1]) if rest[:1] == ["--days"] and len(rest) > 1 else 7)
    if cmd == "sent" and len(rest) == 2:
        return sent(rest[0], rest[1])
    if cmd == "report":
        return report()
    if cmd == "wage" and len(rest) >= 2:
        return wage(rest[0], " ".join(rest[1:]))
    if cmd == "wages-load":
        return wages_load(rest)
    if cmd == "sql" and rest:
        return sql(" ".join(rest))
    if cmd == "log":
        return log(rest)
    if cmd == "note" and rest:
        return note(rest)
    if cmd == "digest" and not rest:
        return digest()
    if cmd == "packet" and rest:
        return packet(rest)
    raise SystemExit(__doc__)


def _utf8_console() -> None:
    """Print UTF-8 whatever the console's code page (a Windows pipe defaults to cp1252, which has no check mark,
    arrow or "at least" sign)."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")


if __name__ == "__main__":
    _utf8_console()
    print(main(sys.argv[1:]))
