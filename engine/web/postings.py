"""Postings: filter, sort, open the link, score (fit, apply / stretch / skip with reason), skip several at once."""
from __future__ import annotations

import datetime as dt
import re

from flask import abort, render_template, request, url_for

import repo

from . import freshness, me, ui, wagelens
from .pages import bp

FILTERS = ("status", "employer_id", "fit", "q", "age")
DECISIONS = (("apply", "Apply"), ("stretch", "Apply as stretch"), ("skip", "Skip with reason"))
# Sort control: (key, label). "fit" is the default and groups the list (found postings by fit, then the rest).
SORTS = (("fit", "Best fit"), ("wage", "Level IV wage"), ("posted", "Newest posted"), ("newest", "Newest found"),
         ("employer", "Employer"))
_SORT_KEYS = {
    "fit": wagelens.sort_key,
    "wage": lambda p: (-(p["wl"]["l4"] if p["wl"] else 0), -(p["fit"] or 0), p["id"]),
    "posted": None,                                      # newest dates first, unknown last: freshness.newest
    "newest": None,
    "employer": lambda p: ((p["employer"] or "").lower(), -(p["fit"] or 0), p["id"]),
}
# "operations dashboards Met (SQL/Tableau)" in the scoring notes -> one row of the fit table.
_FIT_ROW = re.compile(r"([^;:\n]+?)\s+(Met|Partial|Gap)\b\s*(\([^)]*\))?")
# The fit rubric from the career skill's posting-intake reference, shown beside the form.
FIT_GUIDE = (
    (5, "Meets every must-have", "Apply; referral first if possible"),
    (4, "One partial must-have", "Apply"),
    (3, "One gap must-have, strong domain match", "Apply as stretch; name the gap honestly"),
    (2, "Two or more gap must-haves", "Skip unless a referral or recruiter invited you"),
    (1, "Wrong domain, or sponsor gate failed", "Skip"),
)


def _filters():
    f = {k: (request.args.get(k) or "").strip() for k in FILTERS}
    if f["fit"] not in ("", "none", "1", "2", "3", "4", "5"):
        f["fit"] = ""
    f["age"] = freshness.clean_age(f["age"])
    return f


def _sort():
    sort = request.args.get("sort", "fit")
    return sort if sort in _SORT_KEYS else "fit"


def group_label(p) -> str:
    """Heading for the default (best fit) order: found postings by fit, everything else after them."""
    if p["status"] != "found":
        return "Other statuses"
    return f"Fit {p['fit']}" if p["fit"] else "Not scored"


def fit_rows(notes) -> list[tuple[str, str, str]]:
    """(ask, Met | Partial | Gap, detail) for each must-have the scoring notes mention."""
    return [(m[1].strip(), m[2], (m[3] or "").strip("()")) for m in _FIT_ROW.finditer(notes or "")]


def _context():
    r = ui.the_repo()
    meta = r.meta("postings")
    return {"statuses": meta["enums"]["status"], "decisions": DECISIONS, "fit_guide": FIT_GUIDE}


def _one(posting_id):
    rows = ui.the_repo().postings_view(posting_id=posting_id)
    if not rows:
        abort(404, description=f"Posting #{posting_id} does not exist.")
    return rows[0]


@bp.get("/postings")
def postings():
    r = ui.the_repo()
    f = _filters()
    try:
        rows = r.postings_view(status=f["status"], employer_id=f["employer_id"], fit=f["fit"], q=f["q"])
    except repo.ValidationError:
        f = {k: "" for k in FILTERS}
        rows = r.postings_view()
    employers = r.query_fixed(
        "SELECT e.id, e.name, COUNT(p.id) AS n FROM employers e JOIN postings p ON p.employer_id = e.id "
        "GROUP BY e.id ORDER BY e.name COLLATE NOCASE")
    sort = _sort()
    by = "found" if sort == "newest" else "posted"                 # the date the age filter reads
    today = dt.date.today()
    rows = [p for p in wagelens.annotate(r, rows, me.get().default_soc) if freshness.within(p, by, f["age"], today)]
    rows = freshness.newest(rows, by) if _SORT_KEYS[sort] is None else sorted(rows, key=_SORT_KEYS[sort])
    counts = r.pipeline()["postings"]
    return render_template("postings.html", title="Postings", active="postings", rows=rows, f=f, sort=sort,
                           sorts=SORTS, ages=freshness.AGES, group_label=group_label if sort == "fit" else None,
                           employers=employers, counts=counts, filtered=any(f.values()), **_context())


@bp.get("/postings/<int:posting_id>")
def posting(posting_id):
    p = wagelens.annotate(ui.the_repo(), [_one(posting_id)], me.get().default_soc)[0]
    application = ui.the_repo().applications_view(p["application_id"])[0] if p["application_id"] else None
    return render_template("posting.html", title=p["title"], active="postings", p=p, application=application,
                           fit_table=fit_rows(p["notes"]), packet=ui.the_repo().packet_for_posting(posting_id),
                           **_context())


@bp.post("/postings/<int:posting_id>/score")
def score_posting(posting_id):
    r = ui.the_repo()
    r.score_posting(posting_id, request.form.get("fit"), request.form.get("decision"),
                    request.form.get("reason", ""), request.form.get("status") or None, actor="user")
    p = wagelens.annotate(r, [_one(posting_id)], me.get().default_soc)[0]
    return ui.done(f"Score saved: {p['title']} (fit {p['fit']}, {ui.label(p['status']).lower()}).",
                   url_for("ui.postings"), "_posting_rows.html", p=p, updated=True, **_context())


@bp.post("/postings/skip")
def skip_postings():
    ids = request.form.getlist("ids")
    if not " ".join(request.form.get("reason", "").split()):
        raise repo.ValidationError("give a reason when skipping, so the call can be checked later")
    n = ui.the_repo().skip_postings(ids, request.form.get("reason", ""), actor="user")
    return ui.done(f"Skipped {n} posting{'s' if n != 1 else ''}.", url_for("ui.postings"))
