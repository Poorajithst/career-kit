"""Sweep: preview new postings from the public feeds, then add them. Never applies to anything."""
from __future__ import annotations

from flask import current_app, render_template, request

from . import actions, me, ui
from .pages import bp


@bp.get("/sweep")
def sweep():
    return render_template("sweep.html", title="Sweep", active="sweep", result=None, mode="")


@bp.post("/sweep")
def sweep_post():
    cfg = current_app.config
    mode = "add" if request.form.get("mode") == "add" else "preview"
    pk = me.pack()   # an invalid pack.yaml raises PackError here: the 503 setup page, not a line in the report
    try:
        result = actions.sweep_run(mode == "preview", fetchers=cfg.get("SWEEP_FETCHERS"), cfg=cfg.get("SWEEP_CONFIG"),
                                   repo_=ui.the_repo(), actor="user", pk=pk)
    except Exception as e:  # the sweep touches the network and the database; the page must stay usable
        current_app.logger.exception("sweep failed")
        result = {"ok": False, "report": [f"{type(e).__name__}: {e}"], "added": 0}
    return render_template("sweep.html", title="Sweep", active="sweep", result=result, mode=mode)
