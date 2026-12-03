"""Employers: a sortable table (priority, track, verdict, H-1B count, restrictions) and a detail view with the
employer's postings and contacts, where verdict, priority and notes can be edited."""
from __future__ import annotations

from flask import abort, render_template, request, url_for

import repo

from . import me, ui, wagelens
from .pages import bp

# (sort key, column heading). Keys are whitelisted in repo.EMPLOYER_SORTS.
SORTABLE = (("name", "Employer"), ("priority", "Priority"), ("track", "Track"), ("verdict", "Verdict"),
            ("h1b", "H-1B filings"), ("restrictions", "Restrictions"), ("postings", "Postings"))
EDIT_FIELDS = ("verdict", "priority", "track", "restrictions", "notes")


@bp.get("/employers")
def employers():
    sort = request.args.get("sort", "priority")
    if sort not in repo.EMPLOYER_SORTS:
        sort = "priority"
    desc = request.args.get("dir") == "desc"
    verdict = request.args.get("verdict", "")
    r = ui.the_repo()
    verdicts = r.meta("employers")["enums"]["verdict"]
    rows = r.employers_view(sort, desc)
    if verdict in verdicts:
        rows = [e for e in rows if e["verdict"] == verdict]
    else:
        verdict = ""
    return render_template("employers.html", title="Employers", active="employers", rows=rows, sort=sort,
                           desc=desc, sortable=SORTABLE, sort_label=dict(SORTABLE)[sort], verdict=verdict,
                           verdicts=verdicts, tracks=me.get().tracks)


@bp.get("/employers/<int:employer_id>")
def employer(employer_id):
    r = ui.the_repo()
    try:
        e = r.get("employers", employer_id)
    except repo.NotFoundError:
        abort(404, description=f"Employer #{employer_id} does not exist.")
    meta = r.meta("employers")
    return render_template(
        "employer.html", title=e["name"], active="employers", e=e,
        postings=wagelens.annotate(r, r.postings_view(employer_id=employer_id), me.get().default_soc),
        contacts=r.list("contacts", {"employer_id": employer_id}, order="name"),
        verdicts=meta["enums"]["verdict"], priorities=meta["enums"]["priority"], tracks=me.get().tracks)


@bp.post("/employers/<int:employer_id>")
def edit_employer(employer_id):
    row = ui.the_repo().update("employers", employer_id, ui.pick(EDIT_FIELDS))
    return ui.done(f"{row['name']} saved.", url_for("ui.employer", employer_id=row["id"]))
