"""HTML pages: the shared blueprint, navigation, Settings and file serving.

Real pages live in their own modules (today, postings, pipeline, employers, plan, people, evidence, stories, wages,
resumes, sweeppage, ...) and register views on this blueprint under the endpoint name ui.<slug>."""
from __future__ import annotations

import pathlib

from flask import Blueprint, abort, current_app, flash, redirect, render_template, send_from_directory, url_for

from . import campaign, me, security

bp = Blueprint("ui", __name__)

# Navigation: (group, [(slug, label)]). Daily use needs only Today; every other page is listed under Settings
# (MORE_PAGES) so it stays one click away without crowding the menu.
NAV = (
    ("Menu", (("today", "Today"), ("settings", "Settings"))),
)

# (slug, label, what it is for): the "All pages" list on Settings.
MORE_PAGES = (
    ("overview", "Overview", "The runway to your next milestone, this week's pace and the Tonight queue"),
    ("plan", "Plan", "Tasks and follow-ups by date"),
    ("log", "Log", "Activity by day: sweeps, sends, packets, notes"),
    ("postings", "Postings", "Every posting found, with filters, scores and skips"),
    ("pipeline", "Pipeline", "Applications by stage"),
    ("employers", "Employers", "Sponsor verdicts and H-1B filing history"),
    ("people", "People", "Contacts, referrals and outreach"),
    ("evidence", "Evidence", "The claims ledger behind every resume line"),
    ("stories", "Stories", "Interview story bank"),
    ("resumes", "Resumes", "Build a variant, log a send by hand"),
    ("approvals", "Approvals", "Approve packets for Mira to submit, within your daily cap"),
    ("playbook", "Playbook", "The application playbook and message templates"),
    ("sweep", "Sweep", "Preview and add postings from the job feeds"),
    ("wages", "Wages", "H-1B wage levels for any job code and city"),
)

SERVABLE = {"out": ".pdf .docx .txt .md .png".split(), "sent": ".pdf .docx .txt".split(), "packets": [".pdf"],
            "jd": [".txt"]}


def _file_base(area) -> pathlib.Path:
    cfg = current_app.config
    r = cfg["REPO"]
    return pathlib.Path({"out": cfg["OUT_DIR"], "sent": r.sent_dir, "packets": r.packets_dir, "jd": r.jd_dir}[area])


@bp.get("/settings")
def settings():
    cfg = current_app.config
    r = cfg["REPO"]
    with r.connect() as con:
        mode = con.execute("PRAGMA journal_mode").fetchone()[0]
    counts = {t: r.count(t) for t in ("postings", "applications", "employers", "contacts", "tasks", "claims")}
    return render_template(
        "settings.html", title="Settings", active="settings", token=cfg["API_TOKEN"],
        token_file=cfg["TOKEN_FILE"], db_path=r.db_path, journal_mode=mode, counts=counts,
        base_url=f"http://127.0.0.1:{cfg['PORT']}/api/v1", targets=me.get().weekly_target,
        pace_start=me.get().pace_start, owner=me.get().owner, goal=me.get().goal, more_pages=MORE_PAGES)


@bp.post("/settings/rotate-token")
def rotate_token():
    cfg = current_app.config
    if cfg["TOKEN_FILE"] is None:
        abort(400, description="This instance uses a temporary token; there is no token file to rotate.")
    cfg["API_TOKEN"] = security.write_token(cfg["TOKEN_FILE"])
    flash("New API token created. Update any script or tool that used the old one.", "ok")
    return redirect(url_for("ui.settings"))


@bp.get("/files/<area>/<path:name>")
def files(area, name):
    """Serve generated resumes (out/), sent copies (sent/), frozen packet resumes (packets/) and JD
    snapshots (jd/). Nothing else; no traversal, no hidden files."""
    if area not in SERVABLE:
        abort(404)
    base = _file_base(area).resolve()
    target = (base / name).resolve()
    if base not in target.parents or target.suffix.lower() not in SERVABLE[area] \
            or any(part.startswith(".") for part in pathlib.PurePosixPath(name).parts):
        abort(404)
    if not target.is_file():
        abort(404)
    return send_from_directory(base, str(target.relative_to(base)),
                               as_attachment=target.suffix.lower() == ".docx")
