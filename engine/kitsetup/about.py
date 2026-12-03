"""The `about` section: the resume content (content/master.yaml), one claim per resume line, the user's own
facts as claims, and the owner's name in settings.yaml."""
from __future__ import annotations

import copy
import re

from kitsetup.answers import as_date
from kitsetup.state import Staged

FIELDS = ("owner", "resume_file", "stated_on", "content", "facts")
FACT_STATUSES = ("candidate_stated", "pending")
OWN_LISTS = ("experience", "skills", "education")  # list sections with their own claim rules
MASTER = "content/master.yaml"
SETTINGS = "settings.yaml"


def file_stem(owner: str) -> str:
    return re.sub(r"\W+", "_", owner).strip("_") + "_Resume"


def _is_text(value) -> bool:
    return isinstance(value, str) and value.strip() != ""


def _need_text(obj: dict, key: str, where: str, problems: list[str]) -> None:
    if not _is_text(obj.get(key)):
        problems.append(f"{where}.{key}: expected text, got {obj.get(key)!r}")


def _need_list(obj: dict, key: str, where: str, problems: list[str]) -> list:
    """obj[key] as a list (missing counts as empty); a problem when it is something else."""
    value = obj.get(key)
    if value is None:
        return []
    if not isinstance(value, list):
        problems.append(f"{where}.{key}: expected a list, got {type(value).__name__}")
        return []
    return value


def _mappings(items: list, where: str, problems: list[str]):
    """(index, item) for each mapping item; a problem for each other item."""
    for i, item in enumerate(items):
        if isinstance(item, dict):
            yield i, item
        else:
            problems.append(f"{where}[{i}]: expected a mapping, got {type(item).__name__}")


def _check_experience(content: dict, where: str, problems: list[str]) -> None:
    for i, emp in _mappings(_need_list(content, "experience", where, problems), f"{where}.experience", problems):
        ew = f"{where}.experience[{i}]"
        _need_text(emp, "employer", ew, problems)
        for j, pos in _mappings(_need_list(emp, "positions", ew, problems), f"{ew}.positions", problems):
            pw = f"{ew}.positions[{j}]"
            _need_text(pos, "title", pw, problems)
            _need_text(pos, "dates", pw, problems)
            for k, group in _mappings(_need_list(pos, "groups", pw, problems), f"{pw}.groups", problems):
                gw = f"{pw}.groups[{k}]"
                for n, bullet in _mappings(_need_list(group, "bullets", gw, problems), f"{gw}.bullets", problems):
                    _need_text(bullet, "text", f"{gw}.bullets[{n}]", problems)


def _check_content(content, problems: list[str]) -> None:
    where = "about.content"
    if not isinstance(content, dict):
        problems.append(f"{where}: expected a mapping in the master.yaml shape, got {type(content).__name__}")
        return
    for key in ("meta", "header"):
        if content.get(key) is not None and not isinstance(content[key], dict):
            problems.append(f"{where}.{key}: expected a mapping, got {type(content[key]).__name__}")
    if content.get("summary") is not None and not isinstance(content["summary"], str):
        problems.append(f"{where}.summary: expected text, got {content['summary']!r}")
    _check_experience(content, where, problems)
    for i, skill in _mappings(_need_list(content, "skills", where, problems), f"{where}.skills", problems):
        _need_text(skill, "label", f"{where}.skills[{i}]", problems)
        _need_text(skill, "detail", f"{where}.skills[{i}]", problems)
    for i, edu in _mappings(_need_list(content, "education", where, problems), f"{where}.education", problems):
        _need_text(edu, "degree", f"{where}.education[{i}]", problems)
        _need_text(edu, "school", f"{where}.education[{i}]", problems)
    for key, value in content.items():
        if key in OWN_LISTS or not isinstance(value, list):
            continue
        for i, item in enumerate(value):
            if not isinstance(item, (str, dict)):
                problems.append(f"{where}.{key}[{i}]: expected text or a mapping, got {type(item).__name__}")


def _check_facts(facts, problems: list[str]) -> list[dict]:
    if facts is None:
        return []
    if not isinstance(facts, list):
        problems.append(f"about.facts: expected a list, got {type(facts).__name__}")
        return []
    for i, fact in _mappings(facts, "about.facts", problems):
        _need_text(fact, "claim", f"about.facts[{i}]", problems)
        _need_text(fact, "value", f"about.facts[{i}]", problems)
        if fact.get("status") not in FACT_STATUSES:
            problems.append(f"about.facts[{i}].status: must be {' or '.join(FACT_STATUSES)}, "
                            f"got {fact.get('status')!r}")
    return facts


def _scalar_text(value) -> str | None:
    if value is None or isinstance(value, (bool, dict, list)):
        return None
    return str(value)


def claims_from_content(content: dict, source: str, source_date: str) -> list[dict]:
    """One candidate_stated claim per resume line of `content` (master.yaml shape). `source` is the claims'
    source text (e.g. "resume file <name>")."""
    rows = []

    def add(claim: str, value: str) -> None:
        rows.append({"claim": claim, "value": value, "source": source, "source_date": source_date,
                     "status": "candidate_stated", "used_in": "master.yaml", "notes": "from setup"})

    for emp in content.get("experience") or []:
        for pos in emp.get("positions") or []:
            name = f"{emp['employer']} · {pos['title']} · {pos['dates']}"
            add(name, f"{pos['title']}, {emp['employer']}, {pos['dates']}")
            bullets = [b for group in pos.get("groups") or [] for b in group.get("bullets") or []]
            for n, bullet in enumerate(bullets, 1):
                add(f"{name} · bullet {n}", bullet["text"])
    if content.get("summary") is not None:
        add("summary", content["summary"])
    for skill in content.get("skills") or []:
        add(f"skills · {skill['label']}", skill["detail"])
    for edu in content.get("education") or []:
        parts = [_scalar_text(edu.get(k)) for k in ("degree", "school", "year")]
        add(f"education · {edu['school']} · {edu['degree']}", ", ".join(p for p in parts if p))
    for key, value in content.items():
        if key in OWN_LISTS or not isinstance(value, list):
            continue
        for n, item in enumerate(value, 1):
            if isinstance(item, dict):
                text = " · ".join(t for t in map(_scalar_text, item.values()) if t)
            else:
                text = item
            add(f"{key} · {n}", text)
    return rows


def _with_file_stem(content: dict, owner: str) -> dict:
    """A copy of `content` with meta first and meta.file_stem set (the answers' own stem is kept)."""
    meta = dict(content.get("meta") or {})
    meta["file_stem"] = meta.get("file_stem") or file_stem(owner)
    return {"meta": meta, **{k: copy.deepcopy(v) for k, v in content.items() if k != "meta"}}


def stage(section: dict, st: Staged, problems: list[str]) -> None:
    if not isinstance(section, dict):
        problems.append(f"about: expected a mapping, got {type(section).__name__}")
        return
    start = len(problems)
    for key in section:
        if key not in FIELDS:
            problems.append(f"about.{key}: unknown field; known: {', '.join(FIELDS)}")
    _need_text(section, "owner", "about", problems)
    _need_text(section, "resume_file", "about", problems)
    resume_file = section.get("resume_file")
    if _is_text(resume_file) and ("/" in resume_file or "\\" in resume_file):
        problems.append(f"about.resume_file: the file name only, without folders (got {resume_file!r})")
    stated_on = as_date(section.get("stated_on"), "about.stated_on", problems)
    _check_content(section.get("content"), problems)
    facts = _check_facts(section.get("facts"), problems)
    if len(problems) > start:
        return

    owner = section["owner"].strip()
    content = _with_file_stem(section["content"], owner)
    rows = claims_from_content(content, f"resume file {resume_file}", stated_on.isoformat())
    rows += [{"claim": f["claim"], "value": f["value"], "status": f["status"], "source": "setup interview",
              "source_date": stated_on.isoformat(), "notes": "from setup"} for f in facts]
    seen = set()
    for row in rows:
        if row["claim"] in seen:
            problems.append(f"about: two entries give the same claim {row['claim']!r}; make them differ")
        seen.add(row["claim"])
    if len(problems) > start:
        return
    st.write_yaml(MASTER, content)
    st.update_yaml(SETTINGS, {"owner": owner})
    st.claims.extend(rows)
