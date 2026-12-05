"""PURA (the autofill extension): helpers shared by the tracker and the setup status check.

Web-framework-free on purpose: it imports nothing from engine/web, so kitsetup/status.py can use it.
"""
from __future__ import annotations

import hashlib
import http.client
import json
import pathlib
import shutil
import sqlite3
import sys
import urllib.error
import urllib.request

import autofill
import deps

HERE = pathlib.Path(__file__).resolve().parent
EXT_DIR = HERE.parent / "extension"
DIST = EXT_DIR / "dist"
TRACKER_URL = "http://127.0.0.1:5057/"
STAMP_TREES = ("src", "public")
STAMP_FILES = ("wxt.config.ts", "package.json", "pnpm-lock.yaml", "scripts/postbuild.cjs")

# PURA's own defaults and labels (extension/src/lib/settings.ts, components/settings-modal.tsx).
MIRA_DEFAULTS = {"hideOverlay": False, "overlayDismissMs": 8000, "skipEeo": False, "skipSalary": False,
                 "saveApplications": True, "mlDisabled": False, "verboseLogging": False}
SWITCH_LABELS = {"hideOverlay": "Hide overlay", "overlayDismissMs": "Overlay dismiss timer",
                 "skipEeo": "Skip EEO questions", "skipSalary": "Skip salary fields",
                 "saveApplications": "Save applications to history", "mlDisabled": "Disable ML classifier",
                 "verboseLogging": "Verbose console logging"}
DISMISS_LABELS = {4000: "4s", 8000: "8s", 15000: "15s", None: "Never"}
_version = deps._version

CONNECTED_PREFIX = "PURA connected to the tracker"


def read_token(path) -> str | None:
    """The token in `path`, or None when there is no file or it is too short to be one. Never logged."""
    if path is None:
        return None
    try:
        token = pathlib.Path(path).read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return None
    return token if len(token) >= 32 else None


def token_fingerprint(token: str) -> str:
    """First 12 hex characters of sha256(token): names a token in the log without revealing it."""
    return hashlib.sha256(token.encode()).hexdigest()[:12]


def connected_at(db: pathlib.Path, fingerprint: str) -> str | None:
    """The timestamp of the connection row for this token fingerprint, or None. Opens the database read-only, so a
    missing file stays missing."""
    db = pathlib.Path(db)
    if not db.exists():
        return None
    summary = f"{CONNECTED_PREFIX} (token {fingerprint})"
    try:
        con = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    except sqlite3.Error:
        return None
    try:
        row = con.execute("SELECT ts FROM events WHERE actor = 'extension' AND kind = 'note' AND summary = ? "
                          "ORDER BY id LIMIT 1", (summary,)).fetchone()
    except sqlite3.Error:
        return None
    finally:
        con.close()
    return row[0] if row else None


def source_hash(ext_dir) -> tuple[str, int]:
    """(sha256 hex, file count) of the extension sources: the rule in extension/scripts/stamp.cjs."""
    ext_dir = pathlib.Path(ext_dir)
    found = []
    for tree in STAMP_TREES:
        root = ext_dir / tree
        if root.is_dir():
            found += [p for p in root.rglob("*") if p.is_file() and not p.is_symlink()]
    found += [ext_dir / rel for rel in STAMP_FILES if (ext_dir / rel).is_file()]
    files = {}
    for p in found:
        rel = p.relative_to(ext_dir).as_posix()
        parts = rel.split("/")
        if "__tests__" in parts or rel.startswith("src/test/") or any(s.startswith(".") for s in parts):
            continue
        files[rel] = p
    digest = hashlib.sha256()
    for rel in sorted(files, key=lambda r: r.encode("utf-8")):
        digest.update(rel.encode("utf-8") + b"\0" + files[rel].read_bytes() + b"\0")
    return digest.hexdigest(), len(files)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # a 3xx is returned as an error, so it counts as "not the tracker"


# No proxy (Chrome bypasses proxies for loopback) and no redirects.
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())


def _reach(url: str) -> bool:
    """True only when `url` answers 200 with the tracker's `X-Career-Kit: 1` header."""
    try:
        with _OPENER.open(url, timeout=2) as resp:
            return resp.status == 200 and resp.headers.get("X-Career-Kit") == "1"
    except (OSError, ValueError, http.client.HTTPException):
        return False


def _extension_row(ext_dir: pathlib.Path) -> deps.Check:
    dist = ext_dir / "dist"
    manifest, stamp = dist / "manifest.json", dist / "kit-build.json"
    if not manifest.is_file() or not stamp.is_file():
        return deps.Check("extension", False, "dist/ is missing",
                          "the prebuilt extension is missing; restore extension/dist from git")
    try:
        recorded = json.loads(stamp.read_text(encoding="utf-8")).get("source_sha256")
    except (OSError, ValueError, AttributeError):
        recorded = None
    if recorded != source_hash(ext_dir)[0]:
        return deps.Check("extension", False, "dist/ does not match the source",
                          "dist is older than the source: cd extension, then pnpm build, then reload PURA in "
                          "chrome://extensions")
    return deps.Check("extension", True, "dist/ matches the source", "")


def check(home, *, ext_dir=EXT_DIR, reach=_reach, code: bool = False, which=shutil.which, run=_version,
          platform: str = sys.platform) -> list:
    """Read-only check of the extension, tracker, token, connection and profile. Creates nothing under `home`."""
    home, ext_dir = pathlib.Path(home), pathlib.Path(ext_dir)
    rows = [_extension_row(ext_dir)]
    up = bool(reach(TRACKER_URL))
    rows.append(deps.Check("web", up, TRACKER_URL if up else "not answering", "start the tracker: python3 engine/web.py"))
    token = read_token(home / ".autofill_token")
    rows.append(deps.Check("token", token is not None, "present" if token else "missing or invalid",
                           "python3 engine/ct.py autofill-token"))
    db = home / "tracker.db"
    when = connected_at(db, token_fingerprint(token)) if token else None
    if when:
        rows.append(deps.Check("connected", True, f"since {when}", ""))
    else:
        fix = ("in PURA: Settings → Tracker, paste the token, Save token, then Test connection" if db.exists()
               else "python3 engine/ct.py init first, then in PURA: Settings → Tracker, paste the token, "
                    "Save token, then Test connection")
        rows.append(deps.Check("connected", False, "no connection for the current token", fix))
    try:
        autofill.load_profile(home / "profile.yaml")
        rows.append(deps.Check("profile", True, "approved", ""))
    except autofill.ProfileError as e:
        rows.append(deps.Check("profile", False, str(e), "/setup forms"))
    if code:
        rows += deps.check_node(which, run, platform)
    return rows


def switch_lines(choice: dict) -> list:
    """One instruction per PURA switch that differs from PURA's default."""
    lines = []
    for key, value in ((choice or {}).get("switches") or {}).items():
        if key not in MIRA_DEFAULTS or value == MIRA_DEFAULTS[key]:
            continue
        if key == "overlayDismissMs":
            shown = str(value) if isinstance(value, (list, dict)) else DISMISS_LABELS.get(value, str(value))
        else:
            shown = "on" if value else "off"
        lines.append(f'In PURA → Settings, set "{SWITCH_LABELS[key]}" to {shown}')
    return lines
