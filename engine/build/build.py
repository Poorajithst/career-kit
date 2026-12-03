#!/usr/bin/env python3
"""Build resume PDF, DOCX and plain-text check from content/master.yaml (+ optional variant overlay).

The section list, order, headings, page cap, keywords and lints come from me/pack.yaml.
Exit status 1 when the report has a problem (over the page cap, contact not extractable, lint hits).

Usage:
  python3 engine/build/build.py                # master
  python3 engine/build/build.py --variant content/variants/<name>.yaml   (run from your me/ folder)
Outputs (since 30 Nov 2026) land in out/pdf/, out/docx/, out/html/ and out/checks/ (<stem>.txt + <stem>.report.txt).
"""
import argparse, json, pathlib, re, shutil, subprocess, sys
from dataclasses import dataclass, field
import yaml
from jinja2 import Environment, FileSystemLoader, select_autoescape

ENGINE = pathlib.Path(__file__).resolve().parent.parent
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))
if str(pathlib.Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))  # lint.py, when imported as build.build
import pack as pack_mod  # noqa: E402
import paths  # noqa: E402
import lint  # noqa: E402
from merge import deep_merge  # noqa: E402

CONTENT = paths.content()
BUILD = pathlib.Path(__file__).resolve().parent  # template.html
OUT = paths.out()
OUT_PDF, OUT_DOCX, OUT_HTML, OUT_CHECKS = OUT / "pdf", OUT / "docx", OUT / "html", OUT / "checks"


def load(variant):
    data = yaml.safe_load((CONTENT / "master.yaml").read_text(encoding="utf-8"))
    if variant:
        ov = yaml.safe_load(pathlib.Path(variant).read_text(encoding="utf-8")) or {}
        data = deep_merge(data, ov)
    return data


def sections(data, rules):
    """(key, heading, content) for each section in rules.sections order, skipping keys with no entries."""
    out = []
    for key in rules.sections:
        content = data.get(key)
        if not content:
            if key in rules.required:
                raise ValueError(f"required section '{key}' has no entries in master.yaml")
            continue
        heading = rules.headings.get(key) or pack_mod.SECTIONS[key]
        if key == "graduate_experience":
            heading = rules.headings.get(key) or content.get("heading", "")
        out.append((key, heading, content))
    return out


def render_html(data, rules):
    env = Environment(loader=FileSystemLoader(str(BUILD)), autoescape=select_autoescape(["html"]))
    return env.get_template("template.html").render(sections=sections(data, rules), **data)


def chrome_pdf(html_path, pdf_path):
    chrome = shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")
    if not chrome:
        sys.exit("Chrome not found")
    cmd = [chrome, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
           f"--print-to-pdf={pdf_path}", html_path.as_uri()]
    subprocess.run(cmd, check=True, capture_output=True)


def build_docx(data, rules, docx_path):
    from docx import Document
    from docx.shared import Pt, RGBColor, Inches
    from docx.enum.text import WD_ALIGN_PARAGRAPH

    doc = Document()
    for s in doc.sections:
        s.top_margin = s.bottom_margin = Inches(0.5)
        s.left_margin = s.right_margin = Inches(0.55)
    # Arial is metric-compatible with the PDF's Liberation Sans, so both files paginate alike.
    for style_name in ("Normal", "List Bullet"):
        st = doc.styles[style_name]
        st.font.name = "Arial"
        st.font.size = Pt(10.3)
        st.paragraph_format.line_spacing = 1.2
        st.paragraph_format.space_before = Pt(0)
        st.paragraph_format.space_after = Pt(1)
    # Design (29 Nov 2026, "Quiet Sans"): mirrors build/template.html. Navy for the name, headings and
    # strip figures; lead-ins in ink; muted grey for contact, notes, locations and dates.
    accent = RGBColor(0x14, 0x26, 0x3F)
    muted = RGBColor(0x55, 0x55, 0x55)
    rule = "C9D1DC"
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    def border(p, side, sz, color, space=1):
        """Paragraph border; sz is in eighths of a point."""
        pPr = p._p.get_or_add_pPr()
        pBdr = pPr.find(qn("w:pBdr"))
        if pBdr is None:
            pBdr = OxmlElement("w:pBdr"); pPr.append(pBdr)
        el = OxmlElement(f"w:{side}")
        el.set(qn("w:val"), "single"); el.set(qn("w:sz"), str(sz))
        el.set(qn("w:space"), str(space)); el.set(qn("w:color"), color)
        pBdr.append(el)

    def spacing(run, twentieths):
        """Letter spacing in twentieths of a point."""
        rPr = run._r.get_or_add_rPr()
        el = OxmlElement("w:spacing"); el.set(qn("w:val"), str(twentieths)); rPr.append(el)

    def para(text="", bold=False, size=None, color=None, space_after=2, italic=False, align=None):
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(space_after)
        p.paragraph_format.space_before = Pt(0)
        if align:
            p.alignment = align
        if text:
            r = p.add_run(text)
            r.bold = bold
            r.italic = italic
            if size:
                r.font.size = Pt(size)
            if color:
                r.font.color.rgb = color
        return p

    def heading(text):
        p = para(text.upper(), bold=True, size=9.2, color=accent, space_after=2)
        p.paragraph_format.space_before = Pt(5)
        p.paragraph_format.keep_with_next = True
        spacing(p.runs[0], 20)
        border(p, "bottom", 4, rule, space=1)

    def bullet(text):
        p = doc.add_paragraph(style="List Bullet")
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.keep_together = True
        if isinstance(text, dict):
            if text.get("lead"):
                r = p.add_run(text["lead"] + ": ")
                r.bold = True
            p.add_run(text["text"])
            if text.get("year"):
                r = p.add_run(f" ({text['year']})")
                r.font.color.rgb = muted
        else:
            p.add_run(text)
        return p

    def role_line(left, right, bold_left=True, size=10.5):
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.tab_stops.add_tab_stop(Inches(7.2), alignment=2)  # right tab
        p.paragraph_format.keep_with_next = True
        r = p.add_run(left)
        r.bold = bold_left
        r.font.size = Pt(size)
        r2 = p.add_run("\t" + right)
        r2.font.size = Pt(9.2)
        r2.font.color.rgb = muted

    h = data["header"]
    para(h["name"], bold=True, size=22, color=accent, space_after=2)
    para(h["headline"], bold=True, size=10, space_after=1)
    para("  \u00b7  ".join(h["contact"]), size=9, color=muted, space_after=4)
    if h.get("impact"):
        p = para(space_after=4)
        p.paragraph_format.space_before = Pt(2)
        border(p, "top", 12, "14263F", space=4)
        for i, item in enumerate(h["impact"]):
            if i:
                sep = p.add_run("   |   "); sep.font.size = Pt(9.2); sep.font.color.rgb = RGBColor(0xC9, 0xD1, 0xDC)
            num, _, label = item.partition(" ")
            r = p.add_run(num); r.bold = True; r.font.size = Pt(11.3); r.font.color.rgb = accent
            r = p.add_run(" " + label); r.font.size = Pt(9.2); r.font.color.rgb = muted

    def experience(entries):
        for r in entries:
            role_line(r["employer"], r.get("location", ""))
            if r.get("employer_note"):
                para(r["employer_note"], size=9.2, italic=True, color=muted, space_after=1).paragraph_format.keep_with_next = True
            for pos in r["positions"]:
                role_line(pos["title"], pos["dates"], size=10)
                if pos.get("note"):
                    para(pos["note"], size=9.2, italic=True, color=muted, space_after=1)
                if pos.get("scope"):
                    para(pos["scope"], space_after=2)
                for g in pos["groups"]:
                    if g.get("label"):
                        para(g["label"], bold=True, size=9.2, color=accent, space_after=1)
                    for b in g["bullets"]:
                        bullet(b)

    def graduate_experience(ge):
        if ge.get("context"):
            para(ge["context"], size=9.2, italic=True, color=muted, space_after=2)
        for r in ge["roles"]:
            role_line(r["employer"], r.get("location", ""))
            role_line(r["title"], r["dates"], size=10)
            if r.get("note"):
                para(r["note"], size=9.2, italic=True, color=muted, space_after=1).paragraph_format.keep_with_next = True
            for b in r["bullets"]:
                bullet(b)

    def skills(entries):
        for s in entries:
            p = doc.add_paragraph()
            p.paragraph_format.space_after = Pt(1)
            r = p.add_run(s["label"] + ": ")
            r.bold = True
            p.add_run(s["detail"])

    def education(entries):
        for e in entries:
            p = doc.add_paragraph()
            p.paragraph_format.space_after = Pt(1)
            r = p.add_run(e["degree"])
            r.bold = True
            p.add_run(f", {e['school']} ({e['year']})")

    for key, title, content in sections(data, rules):
        heading(title)
        if key == "summary":
            para(content, space_after=2)
        elif key == "experience":
            experience(content)
        elif key == "graduate_experience":
            graduate_experience(content)
        elif key == "skills":
            skills(content)
        elif key == "education":
            education(content)
        else:
            for x in content:
                bullet(x)

    doc.save(docx_path)


@dataclass
class Report:
    pages: int
    page_limit: int | None
    words: int
    contact_ok: bool
    keywords: dict[str, int]
    missing: list[str]
    hits: list = field(default_factory=list)
    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems and not self.hits and self.contact_ok

    def lines(self) -> list[str]:
        out = [f"Pages: {self.pages}", f"Words: {self.words}", f"Contact extractable: {self.contact_ok}",
               "Keyword counts: " + json.dumps(self.keywords),
               "Missing keywords: " + (", ".join(self.missing) if self.missing else "none")]
        if self.hits:
            out += [f"Lint {h.rule}:{h.line_no}: {h.line}" for h in self.hits]
        else:
            out.append("Lint: none")
        out += [f"Problem: {p}" for p in self.problems]
        return out


def squash(text):
    return re.sub(r"\s+", " ", text)


def evaluate(text, pages, data, rules):
    """Judge the extracted resume text against the pack's rules. Pure: no files, no subprocesses."""
    low = squash(text.lower())
    kws = data.get("meta", {}).get("keywords") or list(rules.keywords)
    found = {k: low.count(k.lower()) for k in kws}
    h = data["header"]
    flat = squash(text)
    must = [h["name"], *h.get("contact", [])]
    contact_ok = all(squash(str(m)) in flat for m in must)
    problems = []
    if rules.max_pages is not None and pages > rules.max_pages:
        problems.append(f"Pages: {pages} over the limit of {rules.max_pages}")
    if not contact_ok:
        problems.append("contact details are not extractable from the PDF text")
    for e in data.get("experience") or []:
        employer = e.get("employer") if isinstance(e, dict) else None
        if employer and squash(str(employer)) not in flat:
            problems.append(f"employer missing from the text: {employer}")
    return Report(pages=pages, page_limit=rules.max_pages, words=len(text.split()), contact_ok=contact_ok,
                  keywords=found, missing=[k for k, n in found.items() if n == 0],
                  hits=lint.run(text, rules.lints, rules.custom_lints), problems=problems)


def checks(pdf_path, txt_path, report_path, data, rules):
    info = subprocess.run(["pdfinfo", str(pdf_path)], capture_output=True, text=True).stdout
    pages = int(re.search(r"Pages:\s+(\d+)", info).group(1))
    subprocess.run(["pdftotext", "-layout", str(pdf_path), str(txt_path)], check=True)
    text = txt_path.read_text(encoding="utf-8", errors="replace")
    report = evaluate(text, pages, data, rules)
    lines = [f"PDF: {pdf_path.relative_to(OUT).as_posix()}", *report.lines()]
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--variant", default=None)
    ap.add_argument("--no-docx", action="store_true")
    a = ap.parse_args()
    try:
        rules = pack_mod.load().resume
    except (pack_mod.MissingPack, pack_mod.PackError) as e:
        sys.exit(str(e))
    for d in (OUT_PDF, OUT_DOCX, OUT_HTML, OUT_CHECKS):
        d.mkdir(parents=True, exist_ok=True)
    data = load(a.variant)
    stem = data["meta"]["file_stem"]
    html_path = OUT_HTML / f"{stem}.html"
    pdf_path = OUT_PDF / f"{stem}.pdf"
    try:
        html_path.write_text(render_html(data, rules), encoding="utf-8")
    except ValueError as e:
        sys.exit(str(e))
    chrome_pdf(html_path, pdf_path)
    if not a.no_docx:
        build_docx(data, rules, OUT_DOCX / f"{stem}.docx")
    report = checks(pdf_path, OUT_CHECKS / f"{stem}.txt", OUT_CHECKS / f"{stem}.report.txt", data, rules)
    if not report.ok:
        sys.exit(1)


if __name__ == "__main__":
    main()
