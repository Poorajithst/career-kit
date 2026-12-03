"""The `pack` section: validate the pack draft named in the answers, then stage it as me/pack.yaml."""
from __future__ import annotations

from pathlib import Path

import pack
import paths
from kitsetup.state import Staged

PACK = "pack.yaml"
SETTINGS = "settings.yaml"
RARE_STOP = ("This profession is rarely sponsored for H-1B (visa_notes.h1b_fit: rare). Read visa_notes with the "
             "user; set pack.rare_ack: true only if they choose to go on.")


def stage(section, st: Staged, problems: list[str], answers_dir: Path | None = None) -> None:
    answers_dir = answers_dir or st.answers_dir
    if not isinstance(section, dict):
        problems.append("pack: expected a mapping with file and rare_ack")
        return
    name = section.get("file")
    if not isinstance(name, str) or not name.strip():
        problems.append("pack.file: required, the pack draft's file name next to the answers file")
        return
    if "rare_ack" in section and not isinstance(section["rare_ack"], bool):
        problems.append("pack.rare_ack: expected true or false")
        return
    draft = (answers_dir or Path(".")) / name
    try:
        loaded = pack.load(draft, paths.sectors_dir())
        text = draft.read_text(encoding="utf-8")
    except pack.MissingPack:
        problems.append(f"pack: {name}: no such file next to the answers file")
        return
    except pack.PackError as e:
        problems += [f"pack: {Path(name).name}: {p}" for p in e.problems]
        return
    except (OSError, UnicodeDecodeError) as e:
        problems.append(f"pack: {name}: cannot be read ({e})")
        return
    targets = st.read_yaml(SETTINGS).get("search")
    chosen = targets.get("sector") if isinstance(targets, dict) else None
    if chosen and chosen != loaded.sector:
        problems.append(f"pack.sector: the pack says {loaded.sector}, targets say {chosen}")
        return
    if loaded.visa_notes.h1b_fit == "rare" and section.get("rare_ack") is not True:
        st.stop = RARE_STOP
        return
    st.files[PACK] = text
    st.update_yaml(SETTINGS, {"default_soc": loaded.occupations[0].soc})
