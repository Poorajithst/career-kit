"""Test bootstrap: puts the repo root and engine/ on sys.path, and points KIT_HOME at a fresh copy of the
synthetic persona (tests/fixtures/persona/me), so no test ever reads or writes a real me/ folder."""
import atexit
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENGINE = ROOT / "engine"
for p in (ROOT, ENGINE):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

if "_KIT_TEST_HOME" not in os.environ:
    from _persona import persona_home

    _home = persona_home()
    os.environ["_KIT_TEST_HOME"] = str(_home)
    atexit.register(shutil.rmtree, _home.parent, True)
for _k in [k for k in os.environ if k.startswith("CT_")]:
    del os.environ[_k]
os.environ["KIT_HOME"] = os.environ["_KIT_TEST_HOME"]
