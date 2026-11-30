"""«Рукопис → текст»: photos of handwritten (or printed) pages -> editable text, offline.

Pipeline per page: orient (EXIF + rotation check) -> flatten/crop the page -> OCR (bundled
East Slavic recognizer) -> group detected fragments into rows and paragraphs -> fix typical
Ukrainian OCR letter swaps with the word list. Rows read with low confidence are reported so
the UI can highlight them for the user to check.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np

from .imaging import flatten_document, rotate, upscale_to_width
from .ocr.engine import OcrLine
from .uk_spell import correct_text

UNCERTAIN_BELOW = 0.75  # row confidence under this is highlighted for checking


@dataclass
class TextRow:
    text: str
    confidence: float
    uncertain: bool


@dataclass
class PageText:
    paragraphs: list[list[TextRow]] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n\n".join("\n".join(r.text for r in p) for p in self.paragraphs)


@dataclass
class HandwritingResult:
    pages: list[PageText]
    corrected_words: int = 0

    @property
    def text(self) -> str:
        return "\n\n\n".join(p.text for p in self.pages if p.paragraphs)

    @property
    def rows(self) -> list[TextRow]:
        return [r for p in self.pages for para in p.paragraphs for r in para]

    @property
    def empty(self) -> bool:
        return not any(p.paragraphs for p in self.pages)


# ------------------------------------------------------------------ layout


def group_rows(lines: Sequence[OcrLine]) -> list[list[OcrLine]]:
    """Fragments on the same visual line (vertical overlap) -> one row, left to right."""
    rows: list[list[OcrLine]] = []
    for ln in sorted(lines, key=lambda x: x.cy):
        for row in rows:
            ref_top = min(r.y0 for r in row)
            ref_bot = max(r.y1 for r in row)
            overlap = min(ln.y1, ref_bot) - max(ln.y0, ref_top)
            if overlap > 0.5 * min(ln.height, ref_bot - ref_top):
                row.append(ln)
                break
        else:
            rows.append([ln])
    rows = [sorted(r, key=lambda x: x.x0) for r in rows]
    return sorted(rows, key=lambda r: min(x.y0 for x in r))


def layout(lines: Sequence[OcrLine]) -> PageText:
    rows = group_rows(lines)
    if not rows:
        return PageText()
    heights = sorted(max(x.y1 for x in r) - min(x.y0 for x in r) for r in rows)
    median_h = heights[len(heights) // 2]
    page = PageText(paragraphs=[[]])
    prev_bottom = None
    for row in rows:
        top = min(x.y0 for x in row)
        if prev_bottom is not None and top - prev_bottom > 1.2 * median_h and page.paragraphs[-1]:
            page.paragraphs.append([])  # a blank line's worth of space: new paragraph
        text = " ".join(x.text.strip() for x in row if x.text.strip())
        # weight confidence by text length so a stray 1-char fragment doesn't dominate
        total = sum(len(x.text) for x in row) or 1
        conf = sum(x.confidence * len(x.text) for x in row) / total
        page.paragraphs[-1].append(TextRow(text, conf, conf < UNCERTAIN_BELOW))
        prev_bottom = max(x.y1 for x in row)
    return page


# ------------------------------------------------------------------ recognition


def _mostly_horizontal(lines) -> bool:
    long_lines = [ln for ln in lines if len(ln.text) >= 4]
    if not long_lines:
        return True
    wide = sum(1 for ln in long_lines if (ln.x1 - ln.x0) > 1.5 * ln.height)
    return wide >= 0.6 * len(long_lines)


def _score(lines) -> float:
    return sum(ln.confidence * len(ln.text) for ln in lines)


def read_page(engine, image: np.ndarray) -> list[OcrLine]:
    page = flatten_document(image)
    page = upscale_to_width(page if page is not None else image, 1600)
    lines = engine.read(page)
    if _mostly_horizontal(lines) and lines:
        return lines
    # sideways / upside-down photo: keep the orientation that reads best
    best = lines
    for degrees in (90, 270, 180):
        cand = engine.read(rotate(page, degrees))
        if _mostly_horizontal(cand) and _score(cand) > _score(best):
            best = cand
    return best


def recognize(engine, images: Sequence[np.ndarray], spellfix: bool = True) -> HandwritingResult:
    pages = [layout(read_page(engine, img)) for img in images]
    corrected = 0
    if spellfix:
        for page in pages:
            for para in page.paragraphs:
                for row in para:
                    row.text, n = correct_text(row.text)
                    corrected += n
    return HandwritingResult(pages, corrected)
