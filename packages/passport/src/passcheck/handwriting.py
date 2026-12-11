"""«Рукопис → текст»: photos of handwritten (or printed) pages -> editable text, offline.

Pipeline per page: orient (EXIF + rotation check) -> flatten/crop the page -> OCR (bundled
East Slavic recognizer) -> group detected fragments into rows and paragraphs -> fix typical
Ukrainian OCR letter swaps with the word list. Rows read with low confidence are reported so
the UI can highlight them for the user to check.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np
from rapidfuzz import fuzz

from zvirka_core.imaging import flatten_document, rotate, upscale_to_width
from zvirka_core.ocr.engine import OcrLine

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


def read_page_with_image(engine, image: np.ndarray) -> tuple[list[OcrLine], np.ndarray]:
    """OCR one page; returns the lines and the (flattened, upright) page image they refer to."""
    page = flatten_document(image)
    page = upscale_to_width(page if page is not None else image, 1600)
    lines = engine.read(page)
    if _mostly_horizontal(lines) and lines:
        return lines, page
    # sideways / upside-down photo: keep the orientation that reads best
    best, best_img = lines, page
    for degrees in (90, 270, 180):
        rotated = rotate(page, degrees)
        cand = engine.read(rotated)
        if _mostly_horizontal(cand) and _score(cand) > _score(best):
            best, best_img = cand, rotated
    return best, best_img


def read_page(engine, image: np.ndarray) -> list[OcrLine]:
    return read_page_with_image(engine, image)[0]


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


# ------------------------------------------------------------------ AI mode (local VLM)

_NUM = re.compile(r"\+?\d[\d ]{4,}\d")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_OCR_TRUST = 0.85  # fast-engine row confidence needed for its reading to be offered
ALT_OPEN, ALT_CLOSE = "[або ", "]"  # "+380… [або +380…?]": two engines disagree on a number


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower()).strip()


def _digits(s: str) -> str:
    return re.sub(r"\D", "", s)


def merge_ai_with_ocr(ai_text: str, ocr: PageText, spellfix: bool = True) -> PageText:
    """Words from the AI model; numbers and emails cross-checked with the fast engine.

    The AI model reads cursive far better but can *confidently* invent digits; the fast engine
    reads digits and Latin text well but is not infallible either (measured on real forms: each
    was wrong on a different phone number). So for each AI line the matching fast-engine row is
    found; where a number/email differs, BOTH versions are shown ("… [або …?]") and the line is
    highlighted. Lines with words not in the dictionary are highlighted too.
    """
    from .uk_spell import correct_text, is_word

    rows = [r for para in ocr.paragraphs for r in para]
    page = PageText(paragraphs=[[]])
    cursor = 0
    for raw in ai_text.split("\n"):
        if not raw.strip():
            if page.paragraphs[-1]:
                page.paragraphs.append([])
            continue
        line = correct_text(raw.strip())[0] if spellfix else raw.strip()
        uncertain = False
        # best matching fast-engine row, searching forward from the previous match
        # (rows further ahead are penalised, so a repeated value - e.g. the same phone number
        # written twice - is matched to its nearest occurrence instead of jumping ahead)
        best_i, best_score, best_raw = None, -1.0, 0.0
        for i in range(max(0, cursor - 3), min(len(rows), cursor + 6)):
            raw_score = fuzz.ratio(_norm(line), _norm(rows[i].text))
            score = raw_score - 3 * abs(i - cursor)
            if score > best_score:
                best_i, best_score, best_raw = i, score, raw_score
        row = rows[best_i] if best_i is not None and best_raw >= 45 else None
        if row is not None:
            cursor = best_i + 1
            for pattern, key in ((_NUM, _digits), (_EMAIL, str.lower)):
                ai_items, ocr_items = pattern.findall(line), pattern.findall(row.text)
                for item in ai_items:
                    if any(key(item) == key(o) for o in ocr_items):
                        continue  # both engines agree
                    uncertain = True
                    if row.confidence >= _OCR_TRUST and len(ai_items) == len(ocr_items):
                        # Measured: each engine is sometimes confidently wrong on digits, so
                        # neither may silently overrule the other - show both for the user.
                        other = ocr_items[ai_items.index(item)]
                        line = line.replace(item, f"{item} {ALT_OPEN}{other}?{ALT_CLOSE}", 1)
        elif _NUM.search(line) or _EMAIL.search(line):
            uncertain = True  # a number nobody else saw: check it
        # Any word not in the dictionary (incl. surnames, which deserve a second look anyway).
        for word in re.findall(r"[А-ЩЬЮЯҐЄІЇа-щьюяґєії'’]{4,}", line):
            if not is_word(word):
                uncertain = True
                break
        page.paragraphs[-1].append(TextRow(line, 0.5 if uncertain else 0.95, uncertain))
    if not page.paragraphs[-1]:
        page.paragraphs.pop()
    return page


def recognize_ai(
    engine,
    images: Sequence[np.ndarray],
    runtime,
    on_progress=None,
    cancel=None,
    spellfix: bool = True,
) -> HandwritingResult:
    """AI mode: local vision model for the words + fast engine to cross-check numbers/emails.

    on_progress(page_index, page_count, partial_text) is called while text is generated.
    """
    from . import vlm

    pages: list[PageText] = []
    for i, img in enumerate(images):
        lines, page_img = read_page_with_image(engine, img)
        fast = layout(lines)
        prepared = vlm.prepare(page_img, lines)

        def stream(text, i=i):
            if on_progress is not None:
                on_progress(i, len(images), text)

        ai_text = vlm.transcribe(runtime, prepared, on_text=stream, cancel=cancel)
        pages.append(merge_ai_with_ocr(ai_text, fast, spellfix) if ai_text.strip() else fast)
    return HandwritingResult(pages, 0)
