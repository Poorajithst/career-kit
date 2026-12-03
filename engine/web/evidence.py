"""Evidence: the claims ledger. Every number, title and date on a resume traces to a claim with a source."""
from __future__ import annotations

from flask import render_template, request, url_for

from . import ui
from .pages import bp

ADD_FIELDS = ("claim", "value", "source", "source_date", "status", "notes")
GATE_MESSAGE = "Add the source: a claim without one cannot go on a resume."


def _page(status="", form=None, error=None, code=200):
    r = ui.the_repo()
    statuses = r.meta("claims")["enums"]["status"]
    rows = r.list("claims", order="claim")
    counts = {s: sum(1 for c in rows if c["status"] == s) for s in statuses}
    if status in statuses:
        rows = [c for c in rows if c["status"] == status]
    else:
        status = ""
    html = render_template("evidence.html", title="Evidence", active="evidence", rows=rows, status=status,
                           statuses=statuses, counts=counts, total=sum(counts.values()), form=form or {},
                           error=error)
    return html, code


@bp.get("/evidence")
def evidence():
    return _page(request.args.get("status", ""))


@bp.post("/evidence")
def add_claim():
    data = ui.pick(ADD_FIELDS)
    if not (data.get("source") or "").strip():
        # The truth gate: nothing enters the ledger without where it came from. Keep what was typed.
        return _page(form=data, error=GATE_MESSAGE, code=400)
    row = ui.the_repo().create("claims", data)
    return ui.done(f"Claim added: {row['claim']}.", url_for("ui.evidence"))


@bp.post("/evidence/<int:claim_id>/status")
def claim_status(claim_id):
    row = ui.the_repo().update("claims", claim_id, ui.pick(("status", "verifier", "source_date")))
    return ui.done(f"Claim marked {ui.label(row['status']).lower()}.", url_for("ui.evidence"))
