"""Dependency check for the kit and the Chrome or Edge lookup. Standard library only.

Everything that touches the machine is injectable so tests run on any OS: `which`, `is_file`, `env`,
`platform`, `find_module`, `version`, `home`. `is_file` always receives the candidate path as a `str`.
"""
import importlib.util
import os
import pathlib
import re
import shutil
import subprocess
import sys
from typing import Mapping, NamedTuple, Optional

PATH_NAMES = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser",
              "chrome", "msedge", "microsoft-edge")
MAC_PATHS = ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
             "/Applications/Chromium.app/Contents/MacOS/Chromium",
             "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge")
WIN_BASES = ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")
WIN_SUFFIXES = (("Google", "Chrome", "Application", "chrome.exe"),
                ("Microsoft", "Edge", "Application", "msedge.exe"))
MODULES = (("yaml", "pyyaml"), ("jinja2", "jinja2"), ("flask", "flask"), ("docx", "python-docx"),
           ("markdown", "markdown"), ("openpyxl", "openpyxl"))
PIP_FIX = "python3 -m pip install pyyaml jinja2 flask python-docx markdown openpyxl"
CHROME_FIX = ("install Google Chrome from https://www.google.com/chrome/ or Microsoft Edge, "
              "or set KIT_CHROME to its path")
POPPLER_FIX = {
    "darwin": "brew install poppler",
    "win32": "install a poppler build for Windows and add its Library\\bin folder to PATH",
}
POPPLER_FIX_DEFAULT = ("sudo apt install poppler-utils (Debian/Ubuntu) "
                       "or sudo dnf install poppler-utils (Fedora)")
NODE_MIN = (20, 19)
NODE_FIX = {
    "win32": "winget install OpenJS.NodeJS.LTS",
    "darwin": "brew install node",
}
NODE_FIX_DEFAULT = "install Node 20.19 or newer from https://nodejs.org/"
PNPM_FIX = "corepack enable pnpm (or: npm install -g pnpm)"


class Check(NamedTuple):
    name: str
    ok: bool
    detail: str
    fix: str


def _is_file(p):
    return pathlib.Path(p).is_file()


def find_chrome(env: Mapping[str, str] = os.environ, platform: str = sys.platform,
                which=shutil.which, is_file=_is_file, home=None) -> Optional[pathlib.Path]:
    """Chrome or Edge executable, or None. Order: KIT_CHROME, PATH names, standard install paths (on macOS,
    /Applications and then the user's own ~/Applications; `home` defaults to Path.home())."""
    override = env.get("KIT_CHROME")
    if override and is_file(override):
        return pathlib.Path(override)
    for name in PATH_NAMES:
        found = which(name)
        if found:
            return pathlib.Path(found)
    candidates = []
    if platform == "darwin":
        user = pathlib.PurePosixPath(home if home is not None else pathlib.Path.home())
        candidates = list(MAC_PATHS) + [str(user / p.lstrip("/")) for p in MAC_PATHS]
    elif platform == "win32":
        for var in WIN_BASES:
            base = env.get(var)
            if base:
                candidates += [str(pathlib.PureWindowsPath(base, *parts)) for parts in WIN_SUFFIXES]
    for c in candidates:
        if is_file(c):
            return pathlib.Path(c)
    return None


def check(env: Mapping[str, str] = os.environ, platform: str = sys.platform, which=shutil.which,
          is_file=_is_file, find_module=importlib.util.find_spec, version=sys.version_info, home=None) -> list:
    rows = []
    v = ".".join(str(x) for x in tuple(version)[:3])
    rows.append(Check("python", tuple(version)[:2] >= (3, 11), v, "install Python 3.11 or newer from https://www.python.org/"))
    for module, _pkg in MODULES:
        found = find_module(module) is not None
        rows.append(Check(module, found, "installed" if found else "not installed", PIP_FIX))
    chrome = find_chrome(env, platform, which, is_file, home)
    rows.append(Check("chrome", chrome is not None, str(chrome) if chrome else "not found", CHROME_FIX))
    fix = POPPLER_FIX.get(platform, POPPLER_FIX_DEFAULT)
    for tool in ("pdfinfo", "pdftotext"):
        found = which(tool)
        rows.append(Check(tool, bool(found), str(found) if found else "not on PATH", fix))
    return rows


def _version(exe) -> str:
    """`<exe> --version` output, or an empty string when it cannot run."""
    try:
        done = subprocess.run([str(exe), "--version"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout.strip() if done.returncode == 0 else ""


def check_node(which=shutil.which, run=_version, platform: str = sys.platform) -> list:
    """Node (20.19 or newer) and pnpm rows, for changing the extension's code."""
    rows = []
    fix = NODE_FIX.get(platform, NODE_FIX_DEFAULT)
    node = which("node")
    if not node:
        rows.append(Check("node", False, "not on PATH", fix))
    else:
        out = run(node)
        m = re.match(r"v?(\d+)\.(\d+)", out or "")
        if not m:
            rows.append(Check("node", False, "version not readable", fix))
        else:
            ok = (int(m.group(1)), int(m.group(2))) >= NODE_MIN
            rows.append(Check("node", ok, out.strip(), fix))
    pnpm = which("pnpm")
    rows.append(Check("pnpm", bool(pnpm), str(pnpm) if pnpm else "not on PATH", PNPM_FIX))
    return rows


def format_rows(rows) -> str:
    lines = []
    for r in rows:
        lines.append(f"ok       {r.name}  {r.detail}" if r.ok else f"MISSING  {r.name}  {r.detail}  fix: {r.fix}")
    return "\n".join(lines)
