#!/usr/bin/env python3
"""Build resume PDF, DOCX and plain-text check from content/master.yaml (+ optional variant overlay).

Usage:
  python3 engine/build/build.py                # master
  python3 engine/build/build.py --variant content/variants/<name>.yaml   (run from your me/ folder)
Outputs (since 30 Nov 2026) land in out/pdf/, out/docx/, out/html/ and out/checks/ (<stem>.txt + <stem>.report.txt).
"""
import argparse, copy, json, pathlib, re, shutil, subprocess, sys
import yaml
from jinja2 import Environment, FileSystemLoader, select_autoescape

ENGINE = pathlib.Path(__file__).resolve().parent.parent
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))
import paths  # noqa: E402

CONTENT = paths.content()
BUILD = pathlib.Path(__file__).resolve().parent  # template.html
OUT = paths.out()
OUT_PDF, OUT_DOCX, OUT_HTML, OUT_CHECKS = OUT / "pdf", OUT / "docx", OUT / "html", OUT / "checks"


def deep_merge(base, overlay):
    """Overlay wins. Dicts merge recursively; lists and scalars replace."""
    if isinstance(base, dict) and isinstance(overlay, dict):
        out = copy.deepcopy(base)
        for k, v in overlay.items():
            out[k] = deep_merge(out[k], v) if k in out else copy.deepcopy(v)
        return out
    return copy.deepcopy(overlay)


def load(variant):
    data = yaml.safe_load((CONTENT / "master.yaml").read_text(encoding="utf-8"))
    if variant:
        ov = yaml.safe_load(pathlib.Path(variant).read_text(encoding="utf-8")) or {}
        data = deep_merge(data, ov)
    return data


def render_html(data):
    env = Environment(loader=FileSystemLoader(str(BUILD)), autoescape=select_autoescape(["html"]))
    return env.get_template("template.html").render(**data)


def chrome_pdf(html_path, pdf_path):
    chrome = shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")
    if not chrome:
        sys.exit("Chrome not found")
    cmd = [chrome, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
           f"--print-to-pdf={pdf_path}", f"file://{html_path}"]
    subprocess.run(cmd, check=True, capture_output=True)


def build_docx(data, docx_path):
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
            r = p.add_run(text["lead"] + ": ")
            r.bold = True
            p.add_run(text["text"])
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

    heading("Summary")
    para(data["summary"], space_after=2)

    if data.get("highlights"):
        heading("Selected Results")
        for x in data["highlights"]:
            bullet(x)

    heading("Professional Experience")
    for r in data["experience"]:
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

    ge = data.get("graduate_experience")
    if ge:
        heading(ge["heading"])
    if ge and ge.get("context"):
        para(ge["context"], size=9.2, italic=True, color=muted, space_after=2)
    for r in (ge["roles"] if ge else []):
        role_line(r["employer"], r.get("location", ""))
        role_line(r["title"], r["dates"], size=10)
        if r.get("note"):
            para(r["note"], size=9.2, italic=True, color=muted, space_after=1).paragraph_format.keep_with_next = True
        for b in r["bullets"]:
            bullet(b)

    heading("Core Skills")
    for s in data["skills"]:
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(1)
        r = p.add_run(s["label"] + ": ")
        r.bold = True
        p.add_run(s["detail"])

    heading("Community Leadership")
    for x in data["leadership"]:
        bullet(x)

    heading("Education and Certifications")
    for e in data["education"]:
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(1)
        r = p.add_run(e["degree"])
        r.bold = True
        p.add_run(f", {e['school']} ({e['year']})")
    p = doc.add_paragraph()
    r = p.add_run("Certifications: "); r.bold = True
    p.add_run("  \u00b7  ".join(data["certifications"]))

    doc.save(docx_path)


def checks(pdf_path, txt_path, report_path, data):
    info = subprocess.run(["pdfinfo", str(pdf_path)], capture_output=True, text=True).stdout
    pages = int(re.search(r"Pages:\s+(\d+)", info).group(1))
    subprocess.run(["pdftotext", "-layout", str(pdf_path), str(txt_path)], check=True)
    text = txt_path.read_text(encoding="utf-8", errors="replace")
    words = len(text.split())
    # Keyword presence: the user's own list in meta.keywords (master.yaml or a variant). The profession pack
    # supplies a default list from Plan 2 on; with none set, no keywords are checked.
    kws = data.get("meta", {}).get("keywords") or []
    low = re.sub(r"\s+", " ", text.lower())
    found = {k: low.count(k.lower()) for k in kws}
    missing = [k for k, n in found.items() if n == 0]
    # Sanity: name, email, phone present in body text
    must = [data["header"]["contact"][2], data["header"]["contact"][1]]
    contact_ok = all(m in text for m in must)
    lines = [f"PDF: {pdf_path.relative_to(OUT).as_posix()}", f"Pages: {pages}", f"Words: {words}",
             f"Contact extractable: {contact_ok}",
             "Keyword counts: " + json.dumps(found),
             "Missing keywords: " + (", ".join(missing) if missing else "none")]
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return pages


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--variant", default=None)
    ap.add_argument("--no-docx", action="store_true")
    a = ap.parse_args()
    for d in (OUT_PDF, OUT_DOCX, OUT_HTML, OUT_CHECKS):
        d.mkdir(parents=True, exist_ok=True)
    data = load(a.variant)
    stem = data["meta"]["file_stem"]
    html_path = OUT_HTML / f"{stem}.html"
    pdf_path = OUT_PDF / f"{stem}.pdf"
    html_path.write_text(render_html(data), encoding="utf-8")
    chrome_pdf(html_path, pdf_path)
    if not a.no_docx:
        build_docx(data, OUT_DOCX / f"{stem}.docx")
    checks(pdf_path, OUT_CHECKS / f"{stem}.txt", OUT_CHECKS / f"{stem}.report.txt", data)


if __name__ == "__main__":
    main()
