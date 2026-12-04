"""JSON API, version 1. Every response is {"ok": bool, "data": ..., "error": null | {"code", "message"}}.

Auth: "Authorization: Bearer <token>" (token file me/.api_token), checked in security.check_api_token
before any handler here runs. All reads and writes go through repo.Repo.
"""
from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request, url_for

import repo

from . import actions, me, security

bp = Blueprint("api", __name__, url_prefix="/api/v1")
RESOURCES = repo.TABLES
RESERVED_ARGS = frozenset({"limit", "offset", "order"})
DEFAULT_LIMIT = 500


def ok(data, status=200, headers=None):
    resp = jsonify(ok=True, data=data, error=None)
    resp.status_code = status
    for k, v in (headers or {}).items():
        resp.headers[k] = v
    return resp


def _repo() -> repo.Repo:
    return current_app.config["REPO"]


def _resource(name):
    if name not in RESOURCES:
        raise repo.NotFoundError(f"unknown resource '{name}'. Resources: {', '.join(RESOURCES)}")
    return name


def _body() -> dict:
    if not request.is_json:
        raise repo.ValidationError("send a JSON object with Content-Type: application/json")
    try:
        data = request.get_json(silent=True)
    except RecursionError:
        raise repo.ValidationError("the JSON body is nested too deeply") from None
    if not isinstance(data, dict):
        raise repo.ValidationError("the request body must be a JSON object of column: value pairs")
    return data


ENDPOINTS = [
    ("GET", "/api/v1", "this index: endpoints, resources, columns, enums"),
    ("GET", "/api/v1/<resource>", "list rows; query args are equality filters (col=value, empty = NULL); "
                                  "order=col or -col; limit (1-1000, default 500); offset. Total in X-Total-Count"),
    ("POST", "/api/v1/<resource>", "create a row from a JSON object; returns the row (201). packets: refused; "
                                   "events: kind note only"),
    ("GET", "/api/v1/<resource>/<id>", "one row"),
    ("PATCH", "/api/v1/<resource>/<id>", "update the given fields; returns the row"),
    ("DELETE", "/api/v1/<resource>/<id>", "delete a row that nothing references (409 otherwise); returns it"),
    ("GET", "/api/v1/due?days=7", "open tasks and follow-ups due within N days, overdue included"),
    ("GET", "/api/v1/pipeline", "counts by application stage and posting status"),
    ("GET", "/api/v1/postings/found", "postings with status found, with employer name and verdict"),
    ("GET", "/api/v1/wages?soc=<SOC>&area=<city>", "DOL prevailing wage levels I-IV for a SOC code and area"),
    ("POST", "/api/v1/postings/<id>/score", "apply-or-skip call: {fit 1-5, decision apply|stretch|skip, reason, "
                                             "status?}; sets fit and status, appends a dated line to notes"),
    ("POST", "/api/v1/build", "build a resume: {variant: master or a name from content/variants}; returns pages, words, "
                              "missing keywords and file names; 500 build_failed with the tool output if it fails"),
    ("POST", "/api/v1/sweep", "sweep the job feeds: {dry_run: bool, default true}; returns the report and the count "
                              "added; dry_run false adds postings with status found"),
    ("POST", "/api/v1/postings/skip", "skip several postings in one transaction: {ids: [..], reason}"),
    ("GET", "/api/v1/profile", "the autofill profile (content/profile.yaml); 409 profile_not_approved until approved"),
    ("GET", "/api/v1/packets/match?url=<tab url>[&packet_id=<id>]", "the open packet whose match key equals the tab "
                                                                    "URL's, merged with the profile; 404 no_packet / "
                                                                    "no_open_packet, 409 ambiguous_match"),
    ("GET", "/api/v1/packets/<id>/resume", "the frozen resume PDF with X-Resume-SHA256; 409 resume_sha_mismatch"),
    ("POST", "/api/v1/packets/<id>/prefilled", "fill report {url, filled, unmatched}; repeatable; status prefilled (approved stays approved)"),
    ("POST", "/api/v1/packets/<id>/submitted", "log the send from the frozen resume; {} or {url?, mode?: manual|auto}; "
                                               "idempotent; auto needs an approved packet and a claim"),
    ("POST", "/api/v1/packets/<id>/claim", "take one of today's auto-submit slots for an approved packet: {} or {url}; "
                                           "409 auto_submit_off / not_approved / auto_submit_ats / daily_cap"),
]


@bp.get("")
@bp.get("/")
def index():
    return ok({
        "name": "Career Campaign API",
        "version": "v1",
        "auth": "Authorization: Bearer <token from me/.api_token>",
        "envelope": {"ok": "bool", "data": "payload or null", "error": "null or {code, message}"},
        "errors": {"400": "validation", "401": "unauthorized", "404": "not_found", "409": "conflict"},
        "policy": "Records and drafts only. Nothing here submits applications or sends messages.",
        "endpoints": [{"method": m, "path": p, "description": d} for m, p, d in ENDPOINTS],
        "resources": _repo().describe(),
    })


@bp.get("/due")
def due():
    return ok(_repo().due(request.args.get("days", 7)))


@bp.get("/pipeline")
def pipeline():
    return ok(_repo().pipeline())


@bp.get("/postings/found")
def postings_found():
    return ok(_repo().postings_found())


@bp.get("/wages")
def wages():
    return ok(_repo().wage(request.args.get("soc", ""), request.args.get("area", "")))


@bp.post("/postings/<int:row_id>/score")
def score_posting(row_id):
    b = _body()
    return ok(_repo().score_posting(row_id, b.get("fit"), b.get("decision"), b.get("reason", ""), b.get("status")))


@bp.post("/postings/skip")
def skip_postings():
    b = _body()
    ids = b.get("ids")
    if not isinstance(ids, list):
        raise repo.ValidationError("ids must be a list of posting ids")
    return ok({"skipped": _repo().skip_postings(ids, b.get("reason", ""))})


@bp.post("/build")
def build_resume():
    """Build a resume variant. HTTP 200 with the usual envelope whenever the files were written, even if the checks
    failed: then data.ok is false and data carries headline, pdf, docx and output, so the caller can still use the
    files. Only a build that wrote nothing is a 500 build_failed."""
    result = actions.build(_body().get("variant", ""), current_app.config["CAREER_DIR"],
                           runner=current_app.config.get("BUILD_RUNNER", actions.subprocess.run))
    if not result["ok"] and not result.get("built"):
        return security.api_error(500, "build_failed", f"Build failed: {result['output']}")
    return ok(result)


@bp.post("/sweep")
def run_sweep():
    dry_run = _body().get("dry_run", True)
    if not isinstance(dry_run, bool):
        raise repo.ValidationError("dry_run must be true or false")
    cfg = current_app.config
    return ok(actions.sweep_run(dry_run, fetchers=cfg.get("SWEEP_FETCHERS"), cfg=cfg.get("SWEEP_CONFIG"), repo_=_repo(),
                                   pk=me.pack()))


@bp.get("/<name>")
def list_rows(name):
    table = _resource(name)
    filters = {k: v for k, v in request.args.items() if k not in RESERVED_ARGS}
    rows = _repo().list(table, filters, order=request.args.get("order"),
                        limit=request.args.get("limit", DEFAULT_LIMIT), offset=request.args.get("offset", 0))
    return ok(rows, headers={"X-Total-Count": str(_repo().count(table, filters))})


@bp.post("/<name>")
def create_row(name):
    table = _resource(name)
    row = _repo().create(table, _body())
    return ok(row, 201, {"Location": url_for("api.get_row", name=table, row_id=row["id"])})


@bp.get("/<name>/<int:row_id>")
def get_row(name, row_id):
    return ok(_repo().get(_resource(name), row_id))


@bp.patch("/<name>/<int:row_id>")
def update_row(name, row_id):
    return ok(_repo().update(_resource(name), row_id, _body()))


@bp.delete("/<name>/<int:row_id>")
def delete_row(name, row_id):
    return ok(_repo().delete(_resource(name), row_id))
