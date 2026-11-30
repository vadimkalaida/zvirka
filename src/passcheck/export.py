"""Save recognized text as .txt or .docx."""

from __future__ import annotations

from pathlib import Path


def save_txt(path: str | Path, text: str) -> Path:
    path = Path(path)
    # UTF-8 with BOM: Notepad and Word on Windows then never mis-detect Cyrillic.
    path.write_text(text, encoding="utf-8-sig", newline="\r\n")
    return path


def save_docx(path: str | Path, text: str, title: str | None = None) -> Path:
    from docx import Document
    from docx.shared import Pt

    path = Path(path)
    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(12)
    if title:
        doc.add_heading(title, level=2)
    for block in text.split("\n\n"):
        para = doc.add_paragraph()
        lines = block.split("\n")
        for i, line in enumerate(lines):
            run = para.add_run(line)
            if i < len(lines) - 1:
                run.add_break()
    doc.save(path)
    return path
