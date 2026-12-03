"""Wages: prevailing wage levels I-IV for a SOC code and area, with the lottery entries each level earns."""
from __future__ import annotations

from flask import render_template, request

from . import me, ui, wagelens
from .campaign import ENTRIES
from .pages import bp

LEVELS = (("IV", "level4"), ("III", "level3"), ("II", "level2"), ("I", "level1"))


@bp.get("/wages")
def wages():
    soc = request.args.get("soc", "").strip()
    area = request.args.get("area", "").strip()
    rows = ui.the_repo().wage(soc, area) if soc else None
    return render_template("wages.html", title="Wages", active="wages", soc=soc, area=area, rows=rows,
                           levels=LEVELS, entries=ENTRIES, default_soc=me.get().default_soc)
