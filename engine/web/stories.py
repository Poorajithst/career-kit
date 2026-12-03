"""Stories: STAR answers with competencies and gaps; a story moves from skeleton to ready."""
from __future__ import annotations

import re

from flask import abort, render_template, url_for

import repo

from . import ui
from .pages import bp

EDIT_FIELDS = ("title", "situation", "task", "action", "result", "competencies", "gaps", "claim_ids", "status")
STAR = (("situation", "Situation", "What was happening, and why it mattered"),
        ("task", "Task", "What you were responsible for"),
        ("action", "Action", "What you did, in the first person"),
        ("result", "Result", "The outcome, with a number if there is one"))


def is_filled(text) -> bool:
    """Real STAR text, not a skeleton placeholder such as "Status (to supply)" or "Plan accepted? Dates?"."""
    text = (text or "").strip()
    if not text or "to supply" in text.lower():
        return False
    return not all(part.strip().endswith("?") for part in re.split(r"(?<=[?.!])\s+", text) if part.strip())


@bp.get("/stories")
def stories():
    r = ui.the_repo()
    order = r.meta("stories")["enums"]["status"]
    rows = sorted(r.list("stories"), key=lambda s: (order.index(s["status"]), s["title"].lower()))
    for s in rows:
        s["filled"] = sum(1 for k, *_ in STAR if is_filled(s[k]))
    return render_template("stories.html", title="Stories", active="stories", rows=rows, order=order)


@bp.post("/stories")
def add_story():
    row = ui.the_repo().create("stories", ui.pick(("title",)))
    return ui.done(f"Story added: {row['title']}.", url_for("ui.story", story_id=row["id"]))


@bp.get("/stories/<int:story_id>")
def story(story_id):
    r = ui.the_repo()
    try:
        s = r.get("stories", story_id)
    except repo.NotFoundError:
        abort(404, description=f"Story #{story_id} does not exist.")
    return render_template("story.html", title=s["title"], active="stories", s=s, star=STAR,
                           statuses=r.meta("stories")["enums"]["status"])


@bp.post("/stories/<int:story_id>")
def edit_story(story_id):
    row = ui.the_repo().update("stories", story_id, ui.pick(EDIT_FIELDS))
    return ui.done(f"{row['title']} saved.", url_for("ui.story", story_id=row["id"]))
