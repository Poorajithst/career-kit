"""A resume (PDF, DOCX or text) as plain text, on any OS."""
from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path


def _pdf(path: Path) -> str:
    exe = shutil.which("pdftotext")
    if not exe:
        raise RuntimeError("pdftotext not found: run python3 engine/ct.py doctor")
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "out.txt"
        r = subprocess.run([exe, "-layout", str(path), str(out)], capture_output=True, text=True)
        if r.returncode != 0 or not out.is_file():
            raise RuntimeError(f"{path.name}: pdftotext could not read it ({r.stderr.strip() or 'no output'})")
        return out.read_text(encoding="utf-8", errors="replace")


def _docx(path: Path) -> str:
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    doc = docx.Document(str(path))
    lines: list[str] = []

    def walk(parent_elm, parent):
        for child in parent_elm.iterchildren():
            if child.tag.endswith("}p"):
                lines.append(Paragraph(child, parent).text)
            elif child.tag.endswith("}tbl"):
                for row in Table(child, parent).rows:
                    seen = set()
                    for cell in row.cells:
                        if id(cell._tc) in seen:  # merged cells repeat
                            continue
                        seen.add(id(cell._tc))
                        walk(cell._tc, cell)

    walk(doc.element.body, doc)
    return "\n".join(lines)


def text_of(path: Path) -> str:
    path = Path(path)
    ext = path.suffix.lower()
    if ext == ".pdf":
        return _pdf(path)
    if ext == ".docx":
        return _docx(path)
    if ext in (".txt", ".md"):
        return path.read_text(encoding="utf-8", errors="replace")
    raise ValueError(f"{path.name}: send a PDF, DOCX or text file")
