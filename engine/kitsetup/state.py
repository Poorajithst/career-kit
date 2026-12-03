"""Staged: every change setup would make, held in memory until all requested sections pass their checks."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml


@dataclass
class Staged:
    home: Path
    files: dict[str, str] = field(default_factory=dict)  # path relative to home (posix) -> new text
    claims: list[dict] = field(default_factory=list)  # claims rows to upsert by `claim`
    tracks: dict[int, str] | None = None  # role tracks to sync into tracker.db
    warnings: list[str] = field(default_factory=list)
    stop: str | None = None  # a reason to stop and ask the user before anything is written
    answers_dir: Path | None = None  # the answers file's folder: drafts named in the answers live beside it

    def read_yaml(self, rel: str) -> dict:
        """The staged text of `rel`, else the file on disk, else {}. Raises ValueError when it is not a mapping."""
        if rel in self.files:
            text = self.files[rel]
        else:
            path = Path(self.home) / rel
            if not path.exists():
                return {}
            text = path.read_text(encoding="utf-8")
        try:
            data = yaml.safe_load(text)
        except yaml.YAMLError as e:
            raise ValueError(f"{rel}: not valid YAML ({' '.join(str(e).split())})") from None
        if data is None:
            return {}
        if not isinstance(data, dict):
            raise ValueError(f"{rel}: expected a mapping, got {type(data).__name__}")
        return data

    def write_yaml(self, rel: str, data: dict) -> None:
        self.files[rel] = yaml.safe_dump(data, sort_keys=False, allow_unicode=True)

    def update_yaml(self, rel: str, keys: dict) -> None:
        """Set the given top-level keys of `rel`; every other key is kept."""
        self.write_yaml(rel, {**self.read_yaml(rel), **keys})
