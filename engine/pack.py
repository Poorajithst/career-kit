"""The profession pack, loaded from me/pack.yaml (written by /setup pack) and checked by hand.

A pack says what the user's field looks like: job codes, title words, level rules, feeds, resume sections and lints,
visa notes. The engine holds no field values of its own; it reads them from here. The sector template
(sectors/<sector>.yaml) supplies defaults and the fields a pack of that sector must state.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Sequence

import yaml

import paths
from merge import deep_merge

SECTORS = ("corporate", "academia", "healthcare", "research")
LEVELS = ("I", "II", "III", "IV")
FEED_KINDS = ("amazon", "greenhouse", "lever", "workday", "ashby", "rss")
SECTIONS = {
    "summary": "Summary", "highlights": "Selected Results", "experience": "Professional Experience",
    "graduate_experience": "", "skills": "Core Skills", "leadership": "Community Leadership",
    "education": "Education", "certifications": "Certifications", "licenses": "Licenses",
    "publications": "Publications", "presentations": "Presentations", "grants": "Grants and Funding",
    "teaching": "Teaching", "research": "Research Experience", "service": "Service",
}
BUILTIN_LINTS = ("filler", "first_person")
REQUIRED = ("pack_version", "name", "sector", "occupations", "titles_include", "visa_notes", "sources_cited")
FORMATS = ("resume", "cv")
H1B_FITS = ("common", "possible", "rare")
WAGE_SOURCES = ("alc", "acwia")
SOC_RE = re.compile(r"^\d{2}-\d{4}(\.\d{2})?$")
DEFAULT_LEVEL_RULE = (LEVELS, None)


class MissingPack(FileNotFoundError):
    def __init__(self, path: Path):
        self.path = Path(path)
        super().__init__(f"{self.path.name} not found at {self.path}. Open Claude Code in the kit folder and run "
                         f"/setup pack to create it.")


class PackError(ValueError):
    """The pack exists but cannot be used. The message names the file and lists every problem, one per line."""

    def __init__(self, path: Path, problems: Sequence[str]):
        self.path = Path(path)
        self.problems = list(problems)
        lines = "\n".join(f"  {p}" for p in self.problems)
        super().__init__(f"{self.path.name} at {self.path} has problems:\n{lines}\n"
                         f"Fix the file, or run /setup pack to rewrite it.")


@dataclass(frozen=True)
class Occupation:
    soc: str
    title: str


@dataclass(frozen=True)
class LevelRule:
    accept_levels: tuple[str, ...]
    blank_level_floor: int | None


@dataclass(frozen=True)
class Site:
    name: str
    url: str
    note: str


@dataclass(frozen=True)
class CustomLint:
    name: str
    pattern: str
    why: str


@dataclass(frozen=True)
class ResumeRules:
    format: str
    max_pages: int | None
    sections: tuple[str, ...]
    required: tuple[str, ...]
    headings: dict[str, str] = field(hash=False)
    keywords: tuple[str, ...]
    lints: tuple[str, ...]
    custom_lints: tuple[CustomLint, ...]


@dataclass(frozen=True)
class VisaNotes:
    h1b_fit: str
    specialty_occupation: str
    cap_exempt: str
    pitfalls: tuple[str, ...]


def terms_pattern(terms: Sequence[str]) -> re.Pattern | None:
    """One case-insensitive pattern matching any term as a whole word or phrase; None for no terms."""
    if not terms:
        return None
    alts = "|".join(re.escape(t) for t in terms)
    return re.compile(rf"(?<!\w)(?:{alts})(?!\w)", re.IGNORECASE)


@dataclass(frozen=True)
class Pack:
    name: str
    sector: str
    occupations: tuple[Occupation, ...]
    titles_include: tuple[str, ...]
    titles_exclude: tuple[str, ...]
    relevance_terms: tuple[str, ...]
    level_rule: LevelRule
    queries: tuple[str, ...]
    feeds: tuple[str, ...]
    sites: tuple[Site, ...]
    resume: ResumeRules
    vocabulary: dict = field(hash=False)
    credentials: tuple[dict, ...]
    visa_notes: VisaNotes
    area_aliases: dict[tuple[str, str], str] = field(hash=False)
    packet_documents: tuple[str, ...]
    wage_source: str = "alc"
    # compiled once at construction; title_ok and relevance run per LCA row over very large files
    _include: re.Pattern | None = field(init=False, repr=False, compare=False, hash=False, default=None)
    _exclude: re.Pattern | None = field(init=False, repr=False, compare=False, hash=False, default=None)
    _relevance: tuple[re.Pattern, ...] = field(init=False, repr=False, compare=False, hash=False, default=())

    def __post_init__(self):
        object.__setattr__(self, "_include", terms_pattern(self.titles_include))
        object.__setattr__(self, "_exclude", terms_pattern(self.titles_exclude))
        object.__setattr__(self, "_relevance", tuple(terms_pattern([t]) for t in self.relevance_terms))

    @property
    def socs(self) -> tuple[str, ...]:
        return tuple(o.soc for o in self.occupations)

    def title_ok(self, title: str) -> bool:
        if self._include is None or not self._include.search(title):
            return False
        return not (self._exclude and self._exclude.search(title))

    def relevance(self, title: str) -> int:
        return sum(1 for p in self._relevance if p.search(title))


def _is_str_list(v) -> bool:
    return isinstance(v, list) and all(isinstance(x, str) for x in v)


def _optional_list(raw: dict, key: str, problems: list[str], where: str | None = None) -> list:
    v = raw.get(key)
    if v is None:
        return []
    if not _is_str_list(v):
        problems.append(f"{where or key}: must be a list of text values")
        return []
    return v


def _check_occupations(raw: dict, problems: list[str]) -> None:
    occ = raw.get("occupations")
    if "occupations" not in raw:
        return
    if not isinstance(occ, list) or not occ:
        problems.append("occupations: need at least one {soc, title} entry")
        return
    for i, o in enumerate(occ):
        if not isinstance(o, dict):
            problems.append(f"occupations[{i}]: must have soc and title")
            continue
        if not SOC_RE.match(str(o.get("soc", ""))):
            problems.append(f"occupations[{i}].soc: must look like 29-1141 or 29-1141.00, got {o.get('soc')!r}")
        if not o.get("title"):
            problems.append(f"occupations[{i}].title: required")


def _check_levels(raw: dict, problems: list[str]) -> None:
    rule = raw.get("level_rule")
    if rule is None:
        return
    if not isinstance(rule, dict):
        problems.append("level_rule: must have accept_levels and blank_level_floor")
        return
    levels = rule.get("accept_levels")
    if not isinstance(levels, list) or not levels or any(x not in LEVELS for x in levels):
        problems.append(f"level_rule.accept_levels: need a non-empty list from {', '.join(LEVELS)}, got {levels!r}")
    floor = rule.get("blank_level_floor")
    if floor is not None and (isinstance(floor, bool) or not isinstance(floor, int) or floor < 0):
        problems.append(f"level_rule.blank_level_floor: must be a whole number or null, got {floor!r}")


def _check_sources(raw: dict, problems: list[str]) -> None:
    search = raw.get("search")
    if search is not None:
        if not isinstance(search, dict):
            problems.append("search: must have queries")
        else:
            _optional_list(search, "queries", problems, "search.queries")
    src = raw.get("sources")
    if src is None:
        return
    if not isinstance(src, dict):
        problems.append("sources: must have feeds and sites")
        return
    feeds = _optional_list(src, "feeds", problems, "sources.feeds")
    bad = [f for f in feeds if f not in FEED_KINDS]
    if bad:
        problems.append(f"sources.feeds: unknown {', '.join(map(repr, bad))}; use {', '.join(FEED_KINDS)}")
    sites = src.get("sites") or []
    if not isinstance(sites, list):
        problems.append("sources.sites: must be a list of {name, url, note}")
        return
    for i, s in enumerate(sites):
        if not isinstance(s, dict) or not s.get("name") or not s.get("url"):
            problems.append(f"sources.sites[{i}]: needs name and url")


def _check_resume(raw: dict, problems: list[str]) -> None:
    res = raw.get("resume")
    if res is None:
        return
    if not isinstance(res, dict):
        problems.append("resume: must have format, sections and so on")
        return
    fmt = res.get("format", "resume")
    if fmt not in FORMATS:
        problems.append(f"resume.format: must be one of {', '.join(FORMATS)}, got {fmt!r}")
    pages = res.get("max_pages")
    if pages is not None and (isinstance(pages, bool) or not isinstance(pages, int) or pages < 1):
        problems.append(f"resume.max_pages: must be a whole number of pages or null, got {pages!r}")
    sections = _optional_list(res, "sections", problems, "resume.sections")
    bad = [s for s in sections if s not in SECTIONS]
    if bad:
        problems.append(f"resume.sections: unknown {', '.join(map(repr, bad))}; use {', '.join(SECTIONS)}")
    required = _optional_list(res, "required", problems, "resume.required")
    missing = [s for s in required if s not in sections]
    if missing:
        problems.append(f"resume.required: {', '.join(map(repr, missing))} not in resume.sections")
    headings = res.get("headings") or {}
    if not isinstance(headings, dict) or any(k not in SECTIONS for k in headings):
        problems.append(f"resume.headings: keys must be section names ({', '.join(SECTIONS)})")
    if not all(isinstance(v, str) for v in headings.values() if isinstance(headings, dict)):
        problems.append("resume.headings: values must be text")
    _optional_list(res, "keywords", problems, "resume.keywords")
    lints = _optional_list(res, "lints", problems, "resume.lints")
    bad = [x for x in lints if x not in BUILTIN_LINTS]
    if bad:
        problems.append(f"resume.lints: unknown {', '.join(map(repr, bad))}; use {', '.join(BUILTIN_LINTS)}")
    custom = res.get("custom_lints") or []
    if not isinstance(custom, list):
        problems.append("resume.custom_lints: must be a list of {name, pattern, why}")
        return
    for i, c in enumerate(custom):
        where = f"resume.custom_lints[{i}]"
        if not isinstance(c, dict) or not c.get("name") or not isinstance(c.get("pattern"), str):
            problems.append(f"{where}: needs name and pattern")
            continue
        try:
            re.compile(c["pattern"])
        except re.error as e:
            problems.append(f"{where}.pattern: not a valid regular expression ({e})")


def _check_rest(raw: dict, problems: list[str]) -> None:
    visa = raw.get("visa_notes")
    if "visa_notes" in raw:
        if not isinstance(visa, dict) or visa.get("h1b_fit") not in H1B_FITS:
            fit = visa.get("h1b_fit") if isinstance(visa, dict) else visa
            problems.append(f"visa_notes.h1b_fit: must be one of {', '.join(H1B_FITS)}, got {fit!r}")
    if isinstance(visa, dict) and visa.get("pitfalls") is not None and not _is_str_list(visa["pitfalls"]):
        problems.append("visa_notes.pitfalls: must be a list of text values")
    if raw.get("vocabulary") is not None and not isinstance(raw["vocabulary"], dict):
        problems.append("vocabulary: must be a mapping such as {verbs: [], terms: []}")
    cited = raw.get("sources_cited")
    if "sources_cited" in raw:
        if not isinstance(cited, list) or not cited:
            problems.append("sources_cited: need at least one {fact, url, date} entry")
        else:
            for i, c in enumerate(cited):
                if not isinstance(c, dict) or not c.get("fact") or not str(c.get("url", "")).startswith("http"):
                    problems.append(f"sources_cited[{i}]: needs fact and an http(s) url")
    aliases = raw.get("area_aliases") or []
    if not isinstance(aliases, list) or any(
            not isinstance(a, dict) or not (a.get("city") and a.get("state") and a.get("area")) for a in aliases):
        problems.append("area_aliases: must be a list of {city, state, area}")
    creds = raw.get("credentials") or []
    if not isinstance(creds, list) or any(not isinstance(c, dict) or not c.get("name") for c in creds):
        problems.append("credentials: must be a list of {name, required, note}")
    if "pack_version" in raw and (isinstance(raw["pack_version"], bool) or raw["pack_version"] != 1):
        problems.append(f"pack_version: must be 1, got {raw['pack_version']!r}")
    if raw.get("wage_source") is not None and raw["wage_source"] not in WAGE_SOURCES:
        problems.append(f"wage_source: must be one of {', '.join(WAGE_SOURCES)}, got {raw['wage_source']!r}")
    if raw.get("packet_documents") is not None and not _is_str_list(raw["packet_documents"]):
        problems.append("packet_documents: must be a list of text values")


def validate(raw: dict, template: dict | None = None, stated: dict | None = None) -> list[str]:
    """Every problem with a pack mapping, each as '<field.path>: <problem>'. Empty when the pack is valid.

    The template's `requires` fields are checked against `stated` (the pack as the user wrote it) when given,
    else against `raw`."""
    problems: list[str] = []
    for key in REQUIRED:
        if key not in raw:
            problems.append(f"{key}: required")
    if "name" in raw and not str(raw["name"] or "").strip():
        problems.append("name: must not be empty")
    if "sector" in raw and raw["sector"] not in SECTORS:
        problems.append(f"sector: must be one of {', '.join(SECTORS)}, got {raw['sector']!r}")
    _check_occupations(raw, problems)
    if "titles_include" in raw:
        inc = raw["titles_include"]
        if not _is_str_list(inc) or not inc:
            problems.append("titles_include: need at least one title word or phrase")
    _optional_list(raw, "titles_exclude", problems)
    _optional_list(raw, "relevance_terms", problems)
    _check_levels(raw, problems)
    _check_sources(raw, problems)
    _check_resume(raw, problems)
    _check_rest(raw, problems)
    present = raw if stated is None else stated
    for key in (template or {}).get("requires") or []:
        if key not in present:
            problems.append(f"{key}: required by the sector template")
    return problems


def _build(m: dict) -> Pack:
    lv = m.get("level_rule")
    level = LevelRule(tuple(lv["accept_levels"]), lv.get("blank_level_floor")) if lv else LevelRule(*DEFAULT_LEVEL_RULE)
    src = m.get("sources") or {}
    res = m.get("resume") or {}
    visa = m["visa_notes"]
    return Pack(
        name=str(m["name"]),
        sector=m["sector"],
        occupations=tuple(Occupation(str(o["soc"]), str(o["title"])) for o in m["occupations"]),
        titles_include=tuple(m["titles_include"]),
        titles_exclude=tuple(m.get("titles_exclude") or ()),
        relevance_terms=tuple(m.get("relevance_terms") or ()),
        level_rule=level,
        queries=tuple((m.get("search") or {}).get("queries") or ()),
        feeds=tuple(src.get("feeds") or ()),
        sites=tuple(Site(str(s["name"]), str(s["url"]), str(s.get("note") or "")) for s in src.get("sites") or ()),
        resume=ResumeRules(
            format=res.get("format", "resume"), max_pages=res.get("max_pages"),
            sections=tuple(res.get("sections") or ()), required=tuple(res.get("required") or ()),
            headings=dict(res.get("headings") or {}), keywords=tuple(res.get("keywords") or ()),
            lints=tuple(res.get("lints") or ()),
            custom_lints=tuple(CustomLint(str(c["name"]), c["pattern"], str(c.get("why") or ""))
                               for c in res.get("custom_lints") or ())),
        vocabulary=dict(m.get("vocabulary") or {}),
        credentials=tuple(dict(c) for c in m.get("credentials") or ()),
        visa_notes=VisaNotes(visa["h1b_fit"], str(visa.get("specialty_occupation") or ""),
                             str(visa.get("cap_exempt") or ""), tuple(visa.get("pitfalls") or ())),
        area_aliases={(str(a["city"]), str(a["state"])): str(a["area"]) for a in m.get("area_aliases") or ()},
        packet_documents=tuple(m.get("packet_documents") or ()),
        wage_source=m.get("wage_source") or "alc",
    )


def _read_yaml(path: Path):
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        raise PackError(path, [f"not valid YAML ({str(e).splitlines()[0]})"]) from None
    except UnicodeDecodeError:
        raise PackError(path, ["not readable as text: save it as UTF-8"]) from None
    except OSError as e:
        raise PackError(path, [f"could not be read ({e.strerror or e})"]) from None


def load(path: Path | None = None, sectors_dir: Path | None = None) -> Pack:
    path = Path(path) if path else paths.pack()
    if not path.is_file():
        raise MissingPack(path)
    raw = _read_yaml(path)
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise PackError(path, ["expected keys such as name, sector and occupations, not a list or a single value"])
    sector = raw.get("sector")
    template, extra = None, []
    if sector in SECTORS:
        tpath = Path(sectors_dir or paths.sectors_dir()) / f"{sector}.yaml"
        if tpath.is_file():
            template = _read_yaml(tpath) or {}
            if not isinstance(template, dict):
                raise PackError(tpath, ["expected a mapping"])
        else:
            extra.append(f"sector: no template sectors/{sector}.yaml")
    merged = deep_merge((template or {}).get("defaults") or {}, raw)
    problems = validate(merged, template, stated=raw) + extra
    if problems:
        raise PackError(path, problems)
    return _build(merged)

