"""Communications: each message template in references/communications.md as a block to fill in and copy.

The app drafts; the user sends. Fill-in and Copy run in the browser (static/app.js)."""
from __future__ import annotations

import re

from flask import render_template

from . import playbook
from .pages import bp

FIELDS = (("name", "Name"), ("company", "Company"), ("title", "Job title"), ("link", "Posting link"))
HEAD = re.compile(r"^##\s+(?:\d+\.\s*)?(.+)$", re.M)
# A sentence in the intro that tells the agent to run a command; the page says where to do it in the app instead.
CLI_SENTENCE = re.compile(r"[^.\n]*`python3 [^`]*`[^.\n]*\.?[ \t]*")
IN_APP = " Log every message you send on the contact's page in [People](/people), with Log the contact. "


def _plain(body):
    """Template text without markdown markers: quote prefixes and bold stars removed, blank edges trimmed."""
    lines = [re.sub(r"^>\s?", "", ln).replace("**", "") for ln in body.strip().splitlines()]
    return "\n".join(lines).strip()


def split_templates(text):
    """(intro, [(heading, text)]) from the ## sections of a communications file."""
    text = playbook.FRONTMATTER.sub("", text)
    parts = HEAD.split(text)
    intro = parts[0]
    blocks = [(parts[i].strip(), _plain(parts[i + 1])) for i in range(1, len(parts) - 1, 2)]
    intro = re.sub(r"^#\s.*$", "", intro, count=1, flags=re.M).strip()
    replacement = iter([IN_APP])
    intro = CLI_SENTENCE.sub(lambda m: next(replacement, ""), intro)
    return intro.strip(), blocks


@bp.get("/playbook/comms")
def comms():
    intro, blocks = split_templates(playbook._read(playbook._root() / "references" / "communications.md"))
    return render_template("comms.html", title="Communications", active="playbook", intro=playbook.render(intro), blocks=blocks,
                           fields=FIELDS)
