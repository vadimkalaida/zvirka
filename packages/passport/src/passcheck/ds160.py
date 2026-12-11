"""Extract the passport-checkable fields from DS-160 review-page screenshots or pasted text.

Both paths share one label dictionary. Labels of fields we don't compare are still recognized,
so their values are never attributed to a neighboring compared field (and are then dropped, R8).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from rapidfuzz import fuzz

from zvirka_core.normalize import split_ds160_name

from .models import Ds160Record, FieldId

NAME_PROVIDED = "name_provided"  # split into SURNAME + GIVEN_NAMES

# label text as on the review page -> field (None = recognized but not compared)
LABELS: dict[str, FieldId | str | None] = {
    "Name Provided": NAME_PROVIDED,
    "Full Name in Native Alphabet": FieldId.NATIVE_NAME,
    "Sex": FieldId.SEX,
    "Date of Birth": FieldId.BIRTH_DATE,
    "Country/Region of Birth": FieldId.PLACE_OF_BIRTH,
    "Country/Region of Origin (Nationality)": FieldId.NATIONALITY,
    "Passport/Travel Document Number": FieldId.DOC_NUMBER,
    "Country/Authority that Issued Passport/Travel Document": FieldId.ISSUING_COUNTRY,
    "City where issued": FieldId.AUTHORITY,
    "Issuance Date": FieldId.ISSUE_DATE,
    "Expiration Date": FieldId.EXPIRY_DATE,
    # recognized, not compared
    "Other Names Used": None,
    "Other Name (1)": None,
    "Other Name (2)": None,
    "Telecode Name Used": None,
    "Marital Status": None,
    "City of Birth": None,
    "State/Province of Birth": None,
    "Do you hold or have you held any nationality other than the one indicated above on "
    "nationality?": None,
    "Other Nationality (1)": None,
    "Are you a permanent resident of a country/region other than your country/region of origin "
    "(nationality) above?": None,
    "Other Permanent Resident Country/Region(1)": None,
    "Other Permanent Resident Country/Region(2)": None,
    "National Identification Number": None,
    "U.S. Social Security Number": None,
    "U.S. Taxpayer ID Number": None,
    "Passport/Travel Document Type": None,
    "Passport Book Number": None,
    "State/Province where issued": None,
    "Country/Region where issued": None,
    "Have you ever lost a passport or had one stolen?": None,
}

_MATCH_THRESHOLD = 88


def _norm(s: str) -> str:
    s = s.lower().replace(" ", " ")
    s = re.sub(r"[^a-z0-9/().?\s]", "", s)
    return re.sub(r"\s+", " ", s).strip(" :")


_NORM_LABELS = {_norm(k): v for k, v in LABELS.items()}


def match_label(text: str) -> tuple[str, FieldId | str | None] | None:
    """Best dictionary label for `text` (score >= threshold), else None."""
    t = _norm(text)
    if not t:
        return None
    best, best_score = None, 0.0
    for label in _NORM_LABELS:
        score = fuzz.ratio(t, label)
        if score > best_score:
            best, best_score = label, score
    if best is not None and best_score >= _MATCH_THRESHOLD:
        return best, _NORM_LABELS[best]
    return None


def _clean_value(s: str) -> str:
    # The review page shows every value in upper case; OCR sometimes emits a lower-case look-alike.
    return re.sub(r"\s+", " ", s.replace(" ", " ")).strip(" :").upper()


def _store(record: Ds160Record, target, value: str) -> None:
    value = _clean_value(value)
    if not value or target is None:
        return
    single = Ds160Record()
    if target == NAME_PROVIDED:
        surname, given = split_ds160_name(value)
        if surname:
            single.fields[FieldId.SURNAME] = surname
        if given:
            single.fields[FieldId.GIVEN_NAMES] = given
    else:
        single.fields[target] = value
    record.merge(single)


# ------------------------------------------------------------------ pasted text


def extract_from_text(text: str) -> Ds160Record:
    """Text copied from the DS-160 review page (tab- or newline-separated label/value)."""
    record = Ds160Record()
    current = None  # (target,) of the label waiting for its value
    pending: list[str] = []

    def flush():
        if current is not None:
            _store(record, current[0], " ".join(pending))

    for raw in text.replace("\r", "\n").split("\n"):
        line = raw.strip()
        if not line:
            continue
        label_part, value_part = _split_label_line(line)
        hit = match_label(label_part) if label_part is not None else None
        if hit is None and label_part is None:
            hit = match_label(line)  # bare label without colon
            value_part = "" if hit else None
        if hit is not None:
            flush()
            current, pending = (hit[1],), []
            if value_part:
                pending.append(value_part)
            continue
        if label_part is not None or _UI_NOISE.match(line):
            # An unknown "Something: ..." line or page chrome ends the current value.
            flush()
            current, pending = None, []
            continue
        if current is not None and len(pending) < _MAX_VALUE_LINES:
            pending.append(line)
    flush()
    return record


_MAX_VALUE_LINES = 3
_UI_NOISE = re.compile(r"^(save|back|next|edit\b|print|clear|sign and submit|help)\b", re.I)


def _split_label_line(line: str) -> tuple[str | None, str | None]:
    if "\t" in line:
        left, _, right = line.partition("\t")
        return left, right
    if ":" in line:
        left, _, right = line.partition(":")
        return left, right
    return None, None


# ------------------------------------------------------------------ screenshots


@dataclass
class _LabelBlock:
    target: FieldId | str | None
    top: float
    bottom: float
    line_height: float


def extract_from_ocr(lines) -> Ds160Record:
    """OCR lines of one review-page screenshot -> record (label left, value right)."""
    record = Ds160Record()
    if not lines:
        return record
    split_x = _column_split(lines)
    if split_x is None:
        return record
    left = sorted((ln for ln in lines if ln.x0 < split_x), key=lambda ln: ln.y0)
    right = [ln for ln in lines if ln.x0 >= split_x]

    blocks = _label_blocks(left)
    prev_end = float("-inf")
    for i, block in enumerate(blocks):
        # Windows never overlap: on a small screenshot rows are ~1 line height apart, and the
        # row above's value would otherwise land in both windows ("MARRIED 17 MAY 1988").
        start = max(block.top - 0.6 * block.line_height, prev_end)
        if i + 1 < len(blocks):
            # The smaller height: a two-line question's tall box below would cut this row off.
            end = blocks[i + 1].top - 0.3 * min(block.line_height, blocks[i + 1].line_height)
        else:
            end = block.bottom + 1.5 * block.line_height
        # A left-column line below this label that no label matched starts a new row (an
        # unrecognized question): its value is not this field's ("UKRAINE NO").
        new_row = min((ln.y0 for ln in left if ln.cy > block.bottom and ln.y0 < end), default=None)
        if new_row is not None:
            end = min(end, new_row - 0.3 * block.line_height)
        prev_end = end
        parts = sorted(
            (ln for ln in right if start <= ln.cy < end and not _UI_NOISE.match(ln.text)),
            key=lambda ln: (ln.y0, ln.x0),
        )  # page heading ("Edit Personal Information") and buttons are no values
        _store(record, block.target, " ".join(p.text for p in parts))
    return record


def _column_split(lines) -> float | None:
    """x between the label column and the value column = middle of the widest x0 gap."""
    xs = sorted({round(ln.x0) for ln in lines})
    if len(xs) < 2:
        return None
    gaps = [(b - a, (a + b) / 2) for a, b in zip(xs, xs[1:], strict=False)]
    width, mid = max(gaps)
    if width < 80:
        return None
    return mid


def _label_blocks(left) -> list[_LabelBlock]:
    """Greedily join 1-4 consecutive left-column lines into dictionary labels."""
    blocks: list[_LabelBlock] = []
    i = 0
    while i < len(left):
        best = None
        for n in range(1, 5):
            group = left[i : i + n]
            if len(group) < n:
                break
            if n > 1:
                gap = group[-1].y0 - group[-2].y1
                if gap > 1.2 * group[-2].height:
                    break
            hit = match_label(" ".join(g.text for g in group))
            if hit is not None:
                score = fuzz.ratio(_norm(" ".join(g.text for g in group)), hit[0])
                if best is None or score >= best[0]:
                    best = (score, n, hit)
        if best is None:
            i += 1
            continue
        _, n, hit = best
        group = left[i : i + n]
        blocks.append(
            _LabelBlock(
                target=hit[1],
                top=min(g.y0 for g in group),
                bottom=max(g.y1 for g in group),
                line_height=sum(g.height for g in group) / n,
            )
        )
        i += n
    return blocks


def extract_from_images(engine, images) -> Ds160Record:
    record = Ds160Record()
    for img in images:
        record.merge(extract_from_ocr(engine.read(img)))
    return record
