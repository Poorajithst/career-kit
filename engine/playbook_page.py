#!/usr/bin/env python3
"""Render the career skill and live tracker highlights into one local page: me/playbook.html.

  python3 engine/playbook_page.py      (also run by `python3 engine/ct.py report`)
"""
import datetime as dt
import html
import pathlib
import re
import sqlite3
import sys

import markdown

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import paths  # noqa: E402

SKILL = paths.skill_dir()
DB = paths.db()
SECTIONS = [  # (anchor, nav label, file)
    ("loop", "The loop", SKILL / "SKILL.md"),
    ("sweep", "Job sweep", SKILL / "references" / "job-sweep.md"),
    ("intake", "Posting intake", SKILL / "references" / "jd-intake.md"),
    ("truth", "Truth gate", SKILL / "references" / "truth-gate.md"),
    ("comms", "Communications", SKILL / "references" / "communications.md"),
    ("campaign", "Campaign", SKILL / "references" / "campaign.md"),
    ("review", "Reviewer check", SKILL / "references" / "reviewer.md"),
]


def md_to_html(path):
    text = re.sub(r"\A---\n.*?\n---\n", "", path.read_text(encoding="utf-8"), flags=re.S)  # drop frontmatter
    return markdown.markdown(text, extensions=["tables", "fenced_code", "sane_lists"])


def table(rows, cols):
    if not rows:
        return "<p class='empty'>Nothing here yet.</p>"
    head = "".join(f"<th>{html.escape(c)}</th>" for c in cols)
    body = ""
    for r in rows:
        cells = []
        for c in cols:
            v = "" if r[c] is None else str(r[c])
            cells.append(f"<td><a href='{html.escape(v)}'>open</a></td>" if c == "url" and v else f"<td>{html.escape(v)}</td>")
        body += "<tr>" + "".join(cells) + "</tr>"
    return f"<div class='wrap'><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>"


def live_blocks():
    if not DB.exists():
        return "<p class='empty'>No tracker database yet: run <code>python3 engine/ct.py init</code>.</p>"
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    horizon = (dt.date.today() + dt.timedelta(days=7)).isoformat()
    due = con.execute("SELECT due, title, owner FROM tasks WHERE status IN ('todo','doing','blocked') "
                      "AND due <= ? ORDER BY due", (horizon,)).fetchall()
    found = con.execute("SELECT p.id, e.name AS employer, p.title, p.location, e.verdict, p.url FROM postings p "
                        "JOIN employers e ON e.id = p.employer_id WHERE p.status = 'found' "
                        "ORDER BY e.priority, p.found DESC, p.id LIMIT 15").fetchall()
    pipeline = con.execute("SELECT stage, COUNT(*) AS n FROM applications GROUP BY stage").fetchall()
    con.close()
    stages = ", ".join(f"{r['stage']} {r['n']}" for r in pipeline) or "no applications yet"
    return (f"<h3>Due in the next 7 days</h3>{table(due, ['due', 'title', 'owner'])}"
            f"<h3>New postings to score (status found, top 15)</h3>{table(found, ['id', 'employer', 'title', 'location', 'verdict', 'url'])}"
            f"<p class='meta'>Pipeline: {html.escape(stages)}. Full detail: <a href='../me/dashboard.html'>tracker dashboard</a>.</p>")


CSS = """
:root{--bg:#fbfbfa;--panel:#fff;--fg:#1d1d1f;--mut:#66666d;--line:#e3e3e0;--acc:#1f3a5f;--code:#f2f2ef}
@media (prefers-color-scheme:dark){:root{--bg:#141416;--panel:#1b1b1e;--fg:#ececee;--mut:#9a9aa0;--line:#2c2c30;--acc:#8fb3e0;--code:#232327}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.55 system-ui,-apple-system,sans-serif}
header{padding:20px 16px;border-bottom:1px solid var(--line);background:var(--panel)}
header h1{margin:0;font-size:22px;color:var(--acc)}header p{margin:4px 0 0;color:var(--mut)}
.layout{display:grid;grid-template-columns:200px minmax(0,1fr);gap:32px;max-width:1180px;margin:0 auto;padding:24px 16px}
nav{position:sticky;top:16px;align-self:start}nav a{display:block;padding:6px 10px;border-radius:6px;color:var(--fg);text-decoration:none}
nav a:hover{background:var(--code)}nav .ext{margin-top:12px;border-top:1px solid var(--line);padding-top:12px}
section{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:8px 24px 20px;margin-bottom:24px}
section h1{font-size:20px;color:var(--acc);margin:16px 0 8px}h2{color:var(--acc);font-size:19px}h3{font-size:15px;margin-top:22px}a{color:var(--acc)}
.wrap{overflow-x:auto}table{border-collapse:collapse;width:100%;margin:10px 0;font-size:14px}
th,td{text-align:left;padding:7px 9px;border-bottom:1px solid var(--line);vertical-align:top}
th{color:var(--mut);font-size:12px;text-transform:uppercase;letter-spacing:.03em}
code{background:var(--code);padding:1px 5px;border-radius:4px;font-size:13px}
pre{background:var(--code);padding:12px;border-radius:8px;overflow-x:auto}pre code{padding:0}
blockquote{margin:10px 0;padding:8px 14px;border-left:3px solid var(--acc);background:var(--code);border-radius:0 6px 6px 0}
.empty,.meta{color:var(--mut)}
@media (max-width:760px){.layout{grid-template-columns:1fr}nav{position:static;display:flex;flex-wrap:wrap;gap:4px}
nav .ext{border:0;margin:0;padding:0}section{padding:4px 14px 14px}}
"""


def _master_link() -> str:
    """A link to the built master resume, named from the user's own content/master.yaml (if it exists)."""
    try:
        import yaml
        stem = (yaml.safe_load((paths.content() / "master.yaml").read_text(encoding="utf-8")) or {})["meta"]["file_stem"]
    except (OSError, KeyError, TypeError):
        return ""
    return f"<a href='out/pdf/{html.escape(str(stem))}.pdf'>Master resume (PDF)</a>"


def _goal() -> str:
    import person
    try:
        return person.load().goal
    except (person.MissingSettings, person.SettingsError):
        return "Your search"


def build():
    stamp = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    sections = [(a, label, f) for a, label, f in SECTIONS if f.is_file()]
    nav = "".join(f"<a href='#{a}'>{html.escape(label)}</a>" for a, label, _ in [("now", "This week", None)] + sections)
    nav += f"<div class='ext'><a href='dashboard.html'>Tracker dashboard</a>{_master_link()}</div>"
    body = f"<section id='now'><h2>This week</h2>{live_blocks()}</section>"
    body += "".join(f"<section id='{a}'>{md_to_html(f)}</section>" for a, _, f in sections)
    page = (f"<!doctype html><html lang='en'><head><meta charset='utf-8'>"
            f"<meta name='viewport' content='width=device-width,initial-scale=1'><title>Career playbook</title>"
            f"<style>{CSS}</style></head><body><header><h1>Career playbook</h1>"
            f"<p>{html.escape(_goal())} · local only · generated {stamp}</p></header>"
            f"<div class='layout'><nav>{nav}</nav><main>{body}</main></div></body></html>")
    (paths.home() / "playbook.html").write_text(page, encoding="utf-8")
    return "wrote me/playbook.html"


if __name__ == "__main__":
    print(build())
    sys.exit(0)
