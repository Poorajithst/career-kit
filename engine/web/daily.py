"""The simple Today page: tonight's roles as cards (fit, tailored resume, Apply, Mark applied).

The fuller Today (runway, pace, Tonight queue) lives at /overview (today.py).
"""
from __future__ import annotations

import datetime as dt
import pathlib
import re

import yaml
from flask import current_app, render_template, request, url_for

import repo
import repo_packets

from . import campaign, me, freshness, ui
from .pages import bp

FIT_WORDS = {5: "Excellent", 4: "Strong fit", 3: "Stretch"}
_VARIANT = re.compile(r"^[a-z0-9-]+$")


def fit_word(fit) -> str:
    return FIT_WORDS.get(fit, "")


def _stem(yaml_path: pathlib.Path) -> str | None:
    """meta.file_stem of a resume source file, or None when the file is missing or has none."""
    try:
        data = yaml.safe_load(yaml_path.read_text()) or {}
    except (OSError, yaml.YAMLError):
        return None
    stem = (data.get("meta") or {}).get("file_stem") if isinstance(data, dict) else None
    return stem if isinstance(stem, str) and stem else None


def _label(stem: str) -> str:
    """'X_Resume_Data_Analyst' -> 'Data Analyst'; no suffix -> 'Master resume'."""
    _, sep, suffix = stem.partition("_Resume_")
    return suffix.replace("_", " ") if sep and suffix else "Master resume"


def resume_for(variant, career_dir, out_dir) -> dict:
    """The built PDF for a posting's variant, else the master PDF, else no file.

    Returns {"file": <name in out_dir> | None, "label": str, "tailored": bool}. Only plain variant names
    ([a-z0-9-]+) are looked up, so a stored value can never point outside content/variants/."""
    career_dir, out_dir = pathlib.Path(career_dir), pathlib.Path(out_dir)
    if variant and _VARIANT.match(variant):
        stem = _stem(career_dir / "content" / "variants" / f"{variant}.yaml")
        name = built_pdf(out_dir, stem)
        if name:
            return {"file": name, "label": _label(stem), "tailored": True}
    name = built_pdf(out_dir, _stem(career_dir / "content" / "master.yaml"))
    if name:
        return {"file": name, "label": "Master resume", "tailored": False}
    return {"file": None, "label": "Master resume", "tailored": False}


def built_pdf(out_dir, stem) -> str | None:
    """'pdf/<stem>.pdf' (builds since 30 Nov 2026), else the older flat '<stem>.pdf', relative to out/; else None."""
    if not stem:
        return None
    for name in (f"pdf/{stem}.pdf", f"{stem}.pdf"):
        if (pathlib.Path(out_dir) / name).is_file():
            return name
    return None


SHOWN_STATUSES = ("found", "tailoring", "ready")
MIN_FIT = 3
SPONSOR_VERDICTS = ("SPONSORS", "LIKELY")
RECOMMEND_FIT = 4   # Recommended: fit 4+, proven sponsor, tailored resume PDF, post date seen on a live board


def recommended(card: dict) -> bool:
    """Apply-first mark. A posting with no post date has not been checked on a live board yet, so it waits."""
    return bool((card.get("fit") or 0) >= RECOMMEND_FIT and card.get("employer_verdict") == "SPONSORS"
                and card["resume"].get("tailored") and card.get("posted"))


def _resume(r, posting) -> dict:
    """The resume this role is sent with. An open autofill packet (ready / prefilled) wins: its frozen copy is the file
    the extension uploads, so the card links it and Mark applied logs it. Otherwise the variant PDF, else the master.
    Adds "area" (the /files area) and "packet" (the open packet or None) to the resume_for() dict."""
    pk = r.packet_for_posting(posting["id"])
    if pk and pk["status"] in repo_packets.OPEN_STATUSES:
        frozen = r.frozen_resume(pk)
        return {"file": f"{pk['id']}/{frozen.name}", "label": "autofill packet copy", "tailored": True,
                "area": "packets", "packet": pk}
    cfg = current_app.config
    return {**resume_for(posting.get("variant"), cfg["CAREER_DIR"], cfg["OUT_DIR"]), "area": "out", "packet": None}


def _apply_url(r, posting) -> str | None:
    """The packet's apply URL when a packet exists and the URL is http(s), else the posting URL if safe."""
    for pk in r.list("packets", {"posting_id": posting["id"]}):
        if ui.is_safe_url(pk.get("apply_url")):
            return pk["apply_url"]
    return posting["url"] if ui.is_safe_url(posting.get("url")) else None


def _card(r, posting, day: dt.date) -> dict:
    card = _card_fields(r, posting, day)
    return {**card, "recommended": recommended(card)}


def _card_fields(r, posting, day: dt.date) -> dict:
    return {**posting, "resume": _resume(r, posting), "apply_url": _apply_url(r, posting),
            "fit_word": fit_word(posting.get("fit")), "posted_ago": freshness.ago(posting.get("posted"), day),
            "sponsor": posting.get("employer_verdict") in SPONSOR_VERDICTS}


def _open_postings(r) -> list[dict]:
    return [p for s in SHOWN_STATUSES for p in r.postings_view(status=s)]


def _controls(sort: str, age: str) -> dict:
    """The sort and age links; each keeps the other choice. Defaults (Best fit, Any) stay out of the URL."""
    def href(s, a):
        return url_for("ui.today", sort=None if s == "fit" else s, age=a or None)
    return {"sorts": [{"label": text, "href": href(k, age), "current": k == sort} for k, text in freshness.SORTS],
            "ages": [{"label": text, "href": href(sort, k), "current": k == age} for k, text in freshness.AGES]}


@bp.get("/")
def today():
    r = ui.the_repo()
    now = dt.datetime.now()
    open_ = _open_postings(r)
    sort, age = freshness.clean_sort(request.args.get("sort")), freshness.clean_age(request.args.get("age"))
    by = "found" if sort == "found" else "posted"                               # the date the age chips filter on
    shown = [p for p in open_ if (p.get("fit") or 0) >= MIN_FIT and freshness.within(p, by, age, now.date())]
    cards = [_card(r, p, now.date()) for p in shown]
    if sort == "fit":
        cards.sort(key=lambda c: (c.get("found") or "", c["id"]), reverse=True)   # newest first within a fit ...
        cards.sort(key=lambda c: (-c["fit"], not c["recommended"]))               # ... fit wins, Recommended leads
    else:
        cards = freshness.newest(cards, sort)
    applied = [p for a in r.list("applications", {"applied": now.date().isoformat()})
               for p in r.postings_view(posting_id=a["posting_id"])]
    return render_template(
        "daily.html", title="Today", active="today", owner=me.get().owner, hello=campaign.greeting(now), now=now,
        cards=cards, recommended_count=sum(c["recommended"] for c in cards), applied_today=applied, controls=_controls(sort, age), age=age,
        unscored=sum(1 for p in open_ if p.get("fit") is None),
        master=resume_for(None, current_app.config["CAREER_DIR"], current_app.config["OUT_DIR"]),
        finish=r.packets_view(status="prefilled"))


@bp.post("/today/applied/<int:posting_id>")
def mark_applied(posting_id: int):
    """Log the send for this role with the resume the server resolves for it (never a file named by the form)."""
    r = ui.the_repo()
    rows = r.postings_view(posting_id=posting_id)
    if not rows:
        raise repo.NotFoundError(f"postings #{posting_id} not found")
    posting = rows[0]
    if posting.get("application_id"):
        raise repo.ValidationError("Already applied to this role.")
    pk = r.packet_for_posting(posting_id)
    if pk and pk["status"] == "draft":
        raise repo.ValidationError("This role has a draft autofill packet. Mark the packet ready or abandon it on the "
                                   "posting page first.")
    resume = _resume(r, posting)
    try:
        if resume["packet"]:
            r.submit_packet(resume["packet"]["id"], actor="user")       # logs the frozen copy, closes the packet
        elif resume["file"]:
            r.log_send(posting_id, pathlib.Path(current_app.config["OUT_DIR"]) / resume["file"], actor="user")
        else:
            raise repo.ValidationError("Build a resume first, then mark this role applied.")
    except repo.ConflictError as e:
        if getattr(e, "code", None) == "resume_sha_mismatch":
            raise                                    # the frozen copy changed: say so, never "already applied"
        raise repo.ValidationError("Already applied to this role.") from None
    return ui.done(f"Marked applied: {posting['employer']}, {posting['title']}. Resume saved: {resume['file']}.",
                   url_for("ui.today"))
