"""Setup-writer test helpers: an empty KIT_HOME per test and an editable copy of a fixture answers folder."""
import os
import shutil
import tempfile
from pathlib import Path

import yaml

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "setup"


def fresh_home() -> Path:
    """`<new temp dir with a space in its name>/me`; the `me` folder itself is not created."""
    return Path(tempfile.mkdtemp(prefix="kit setup ")) / "me"


def use_home(test_case, home: Path) -> None:
    """Point KIT_HOME at `home` for one test; restore the previous value and remove the temp dir afterwards."""
    before = os.environ.get("KIT_HOME")
    os.environ["KIT_HOME"] = str(home)

    def restore():
        if before is None:
            os.environ.pop("KIT_HOME", None)
        else:
            os.environ["KIT_HOME"] = before
        shutil.rmtree(home.parent, ignore_errors=True)

    test_case.addCleanup(restore)


def answers_copy(sector: str, home: Path, **overrides) -> Path:
    """Copy tests/fixtures/setup/<sector>/ to `home.parent/answers` and return its answers.yaml. Each keyword
    replaces that top-level section (None removes it)."""
    dest = home.parent / "answers"
    shutil.copytree(FIXTURES / sector, dest)
    path = dest / "answers.yaml"
    if overrides:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        for key, value in overrides.items():
            if value is None:
                data.pop(key, None)
            else:
                data[key] = value
        path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return path


def fixture_answers(sector: str) -> dict:
    """The fixture answers as a mapping, for building overrides."""
    return yaml.safe_load((FIXTURES / sector / "answers.yaml").read_text(encoding="utf-8"))
