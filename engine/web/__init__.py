"""Career Campaign: a local web app and JSON API over me/tracker.db.

    from web import create_app
    app = create_app()                       # real database, token in me/.api_token
    app = create_app(db_path=tmp, testing=True)

Launch with: python3 engine/web.py [--port 5057]
"""
from __future__ import annotations

import hashlib
import os
import pathlib
import secrets
import sys

from flask import Flask

TRACKER = pathlib.Path(__file__).resolve().parent.parent
if str(TRACKER) not in sys.path:
    sys.path.insert(0, str(TRACKER))

import paths  # noqa: E402
import repo  # noqa: E402  (needs the sys.path line above when imported from elsewhere)

from . import campaign, security  # noqa: E402

DEFAULT_PORT = 5057
# Token files default to paths.api_token() / paths.autofill_token() (scoped: the six autofill endpoints only).


def _dir(value, env, default) -> pathlib.Path:
    return pathlib.Path(value or os.environ.get(env) or default)


def _file_config(db_path, sent_dir, out_dir, packets_dir, jd_dir, profile_path) -> dict:
    """REPO, OUT_DIR and PROFILE_PATH. Packets, JD snapshots and the autofill profile default to packets,
    jd and content/profile.yaml unless $CT_PACKETS_DIR, $CT_JD_DIR or $CT_PROFILE is set."""
    db_path = pathlib.Path(db_path or os.environ.get("CT_DB") or paths.db())
    out_dir = pathlib.Path(out_dir or os.environ.get("CT_OUT_DIR") or paths.out())
    return {
        "REPO": repo.Repo(db_path, sent_dir=sent_dir or paths.sent(),
                          packets_dir=_dir(packets_dir, "CT_PACKETS_DIR", paths.packets()),
                          jd_dir=_dir(jd_dir, "CT_JD_DIR", paths.jd()), out_dir=out_dir),
        "OUT_DIR": out_dir,
        "PROFILE_PATH": _dir(profile_path, "CT_PROFILE", paths.profile()),
    }


def _tokens(testing, token_path, autofill_token_path) -> dict:
    """API_TOKEN / TOKEN_FILE (the full token) and AUTOFILL_TOKEN_FILE (the scoped extension token, contract 1 v1.1;
    read on every request, so `ct.py autofill-token --rotate` takes effect at once). With testing=True, a missing
    path means an in-memory full token and no scoped token, so tests never touch the real files."""
    if testing and token_path is None:
        token, token_file = secrets.token_urlsafe(32), None
    else:
        token_file = pathlib.Path(token_path or os.environ.get("CT_API_TOKEN_FILE") or paths.api_token())
        token = security.load_or_create_token(token_file)
    scoped = None if testing and autofill_token_path is None else \
        _dir(autofill_token_path, "CT_AUTOFILL_TOKEN_FILE", paths.autofill_token())
    return {"API_TOKEN": token, "TOKEN_FILE": token_file, "AUTOFILL_TOKEN_FILE": scoped}


def create_app(db_path=None, testing=False, token_path=None, port=DEFAULT_PORT, sent_dir=None, out_dir=None,
               packets_dir=None, jd_dir=None, profile_path=None, autofill_token_path=None,
               settings_path=None):
    """Build the Flask app.

    db_path: SQLite file (default $CT_DB, else me/tracker.db).
    token_path / autofill_token_path: the full API token and the scoped autofill token (see _tokens).
    settings_path: me/settings.yaml (default paths.settings()); the person and the automation choices, read per request.
    packets_dir / jd_dir / profile_path: default $CT_PACKETS_DIR, $CT_JD_DIR, $CT_PROFILE (see _file_config).
    """
    app = Flask(__name__)
    app.json.sort_keys = False  # keep column order in API output
    tokens = _tokens(testing, token_path, autofill_token_path)
    app.config.update(
        TESTING=testing,
        PORT=int(port),
        ALLOWED_HOSTS=frozenset({f"127.0.0.1:{int(port)}", f"localhost:{int(port)}"}),
        **tokens,
        # Session key derived from the token: stable across restarts, so open tabs keep valid CSRF tokens.
        SECRET_KEY=hashlib.sha256(b"career-campaign-session:" + tokens["API_TOKEN"].encode()).hexdigest(),
        SESSION_COOKIE_NAME="cc_session",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Strict",
        MAX_CONTENT_LENGTH=2 * 1024 * 1024,
        **_file_config(db_path, sent_dir, out_dir, packets_dir, jd_dir, profile_path),
        CAREER_DIR=paths.home(),  # the user's folder: cwd of the resume build; BUILD_RUNNER / SWEEP_FETCHERS / SWEEP_CONFIG are test hooks
        PLAYBOOK_DIR=paths.skill_dir(),  # SKILL.md and references/*.md; added by the setup plan
        SETTINGS_PATH=pathlib.Path(settings_path) if settings_path else paths.settings(),  # the person: owner, goal, milestones, targets, tracks (web/me.py)
        PACK_PATH=paths.pack(),  # the profession pack: titles, queries, feeds (web/me.py)
    )
    security.install(app)

    from . import api, autofill_api, errors, pages, ui  # noqa: F401  (autofill_api adds routes to api.bp)
    from . import approvals, comms, daily, employers, evidence, log, people, pipeline, plan, playbook, postings, resumes, stories, sweeppage, today, wages  # noqa: F401  (register views on pages.bp)
    ui.install(app)
    errors.install(app)
    app.register_blueprint(api.bp)
    app.register_blueprint(pages.bp)

    from . import links

    @app.context_processor
    def layout_context():
        return {"nav": pages.NAV, "public_links": links.public_links(app.config["PROFILE_PATH"])}

    return app

