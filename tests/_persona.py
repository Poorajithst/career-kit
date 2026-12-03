"""Synthetic test personas. persona_home() copies a fixture `me/` folder into a fresh temp dir."""
import shutil
import tempfile
from pathlib import Path

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def persona_home(name: str = "persona") -> Path:
    """A fresh copy of tests/fixtures/<name>/me in a temp dir (with a space in its name). Caller removes it."""
    dest = Path(tempfile.mkdtemp(prefix="kit persona ")) / "me"
    shutil.copytree(FIXTURES / name / "me", dest)
    return dest


def init_repo(r):
    """Create the schema and the persona's role tracks (employers.track references them)."""
    import person

    r.init()
    r.sync_tracks(person.load().tracks)
    return r


def plan():
    """The persona's settings (owner, goal, milestones, targets) as a Person, for pure campaign tests."""
    import person

    return person.load(FIXTURES / "persona" / "me" / "settings.yaml")
