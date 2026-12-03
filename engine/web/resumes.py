"""Resumes: build a variant, then log the send of a built PDF against a posting."""
from __future__ import annotations

import pathlib

from flask import abort, current_app, render_template, request, url_for

import repo

from . import actions, ui
from .pages import bp

LOGGABLE = ("found", "tailoring", "ready")


def _pdfs(out_dir) -> list[str]:
    """Built PDFs as paths relative to out/: out/pdf/ (builds since 30 Nov 2026) first, then any older flat files."""
    out = pathlib.Path(out_dir)
    sub = sorted(f"pdf/{p.name}" for p in (out / "pdf").glob("*.pdf") if p.is_file())
    return sub + sorted(p.name for p in out.glob("*.pdf") if p.is_file())


def _chosen() -> int | None:
    """?posting_id=N from Today or a posting page: that posting is preselected in Log the send."""
    value = request.args.get("posting_id", "")
    return int(value) if value.isdigit() else None


def _page(result=None, variant="", code=200):
    cfg = current_app.config
    r = ui.the_repo()
    postings = [p for s in reversed(LOGGABLE) for p in r.list("postings", {"status": s}, order="title")]  # ready first
    employers = {e["id"]: e["name"] for e in r.list("employers")}
    html = render_template("resumes.html", title="Resumes", active="resumes", variants=actions.variants(cfg["CAREER_DIR"]),
                           result=result, variant=variant, postings=postings, employers=employers,
                           pdfs=_pdfs(cfg["OUT_DIR"]), chosen=_chosen())
    return html, code


@bp.get("/resumes")
def resumes():
    return _page()


@bp.post("/resumes/build")
def resume_build():
    cfg = current_app.config
    variant = request.form.get("variant", "")
    result = actions.build(variant, cfg["CAREER_DIR"], runner=cfg.get("BUILD_RUNNER", actions.subprocess.run))
    return _page(result, variant)


@bp.post("/resumes/log-send")
def log_send():
    name = request.form.get("file", "")
    if name not in _pdfs(current_app.config["OUT_DIR"]):  # only a PDF listed from out/, never a typed path
        raise repo.ValidationError("choose one of the built PDFs")
    row = ui.the_repo().log_send(request.form.get("posting_id", ""), pathlib.Path(current_app.config["OUT_DIR"]) / name,
                                 actor="user")
    return ui.done(f"Send logged: {row['file']} (sha256 {row['sha256'][:12]}). The posting is now applied.",
                   url_for("ui.resumes"))
