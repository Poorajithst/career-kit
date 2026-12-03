"""Playbook: the career skill (SKILL.md) and its reference pages, read from PLAYBOOK_DIR (paths.skill_dir()).

Markdown is rendered with raw HTML escaped and unsafe link schemes dropped. Reference pages are served only for
names found in the references/ directory listing."""
from __future__ import annotations

import html
import re

import markdown
from flask import abort, current_app, render_template, url_for
from markdown.extensions import Extension
from markdown.treeprocessors import Treeprocessor

from .pages import bp

FRONTMATTER = re.compile(r"\A---\n.*?\n---\n", re.S)
NAME_OK = re.compile(r"[a-z0-9][a-z0-9-]*")
REF_LINK = re.compile(r"(?:\./)?(?:references/)?([a-z0-9-]+)\.md(#.*)?")
HEADING = re.compile(r"^#\s+(.+)$", re.M)


def _safe_url(url):
    """Allowlist: http(s), #fragment, ?query, or a site-relative /path. The check runs on the decoded URL,
    because Python-Markdown leaves character references (&#106;, &#x09;, &colon;) in the href for the browser."""
    clean = re.sub(r"[\x00-\x20\x7f]", "", html.unescape(url))  # browsers ignore whitespace and controls
    if clean.lower().startswith(("http://", "https://", "#", "?")):
        return True
    return clean.startswith("/") and not clean.startswith(("//", "/\\"))


class _SafeLinks(Treeprocessor):
    """Keep only allowlisted links (see _safe_url); point links to other playbook files at their pages."""

    def run(self, root):
        for el in list(root.iter()):
            attr = {"a": "href", "img": "src"}.get(el.tag)
            url = el.get(attr) if attr else None
            if url is None:
                continue
            if el.tag == "a" and (m := REF_LINK.fullmatch(url.strip())):
                el.set("href", _ref_url(m.group(1)) + (m.group(2) or ""))
            elif el.tag == "img" or not _safe_url(url):
                del el.attrib[attr]  # no images: a remote one would leak a request
        return None


class _Safe(Extension):
    def extendMarkdown(self, md):
        md.preprocessors.deregister("html_block")  # raw HTML blocks stay text, so they are escaped
        md.inlinePatterns.deregister("html")
        md.treeprocessors.register(_SafeLinks(md), "safelinks", 5)


def render(text):
    text = FRONTMATTER.sub("", text)
    return markdown.markdown(text, extensions=["tables", "fenced_code", "sane_lists", _Safe()])


def _root():
    return current_app.config["PLAYBOOK_DIR"]


def _read(path):
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        abort(404)


def _title(text, fallback):
    m = HEADING.search(FRONTMATTER.sub("", text))
    return m.group(1).strip() if m else fallback


def references():
    """[(name, title)] for every .md file in references/, from the directory listing (also the whitelist)."""
    d = _root() / "references"
    names = sorted(p.stem for p in d.glob("*.md") if NAME_OK.fullmatch(p.stem)) if d.is_dir() else []
    return [(n, _title(_read(d / f"{n}.md"), n.replace("-", " ").capitalize())) for n in names]


def _ref_url(name):
    return url_for("ui.comms") if name == "communications" else url_for("ui.playbook_ref", name=name)


NOT_INSTALLED = ("<h1>Playbook</h1><p>The career skill is not installed yet. It arrives with setup; "
                 "open Claude Code in the kit folder and run <code>/setup</code>.</p>")


@bp.get("/playbook")
def playbook():
    skill = _root() / "SKILL.md"
    if not skill.is_file():
        return render_template("playbook.html", title="Playbook", active="playbook", body=NOT_INSTALLED, refs=[],
                               heading=None)
    html = render(_read(skill))
    refs = [(n, t, _ref_url(n)) for n, t in references()]
    return render_template("playbook.html", title="Playbook", active="playbook", body=html, refs=refs, heading=None)


@bp.get("/playbook/<name>")
def playbook_ref(name):
    if name not in {n for n, _ in references()}:
        abort(404)
    text = _read(_root() / "references" / f"{name}.md")
    refs = [(n, t, _ref_url(n)) for n, t in references()]
    return render_template("playbook.html", title=_title(text, name), active="playbook", body=render(text),
                           refs=refs, heading=name)
