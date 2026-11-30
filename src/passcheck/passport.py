"""Passport/ID image -> PassportRecord (MRZ + data page, per-field confidence)."""

from __future__ import annotations

import re
from datetime import date

from .imaging import rotate
from .models import Confidence, FieldId, FieldValue, PassportRecord, Source
from .mrz import MrzReading, is_mrz_candidate, read_mrz, to_fields
from .normalize import fold_to_latin
from .passport_ua import find_anchor, read_data_page


def read_passport(engine, image, today: date | None = None) -> PassportRecord:
    lines, img, reading = _best_orientation(engine, image, today)
    record = PassportRecord()
    page_text_tokens = _page_tokens(lines)

    if reading is not None:
        res = reading.result
        record.issuing_state = res.issuing_state
        record.doc_format = res.doc_format
        record.mrz_valid = res.all_valid
        record.name_truncated = res.name_truncated
        ukrainian = res.issuing_state == "UKR" and res.doc_format == "TD3"
        page = (
            read_data_page(lines, res.surname, res.given_names, res.expiry_date, engine, img, today)
            if ukrainian
            else None
        )
        names_confirmed = reading.recognizers_agree_on_names or _names_seen(
            res.surname, res.given_names, page, page_text_tokens
        )
        number_confirmed = reading.recognizers_agree_on_number or _number_seen(
            res.doc_number, page, page_text_tokens
        )
        record.fields.update(to_fields(res, names_confirmed, number_confirmed))
        if page is not None:
            record.ukrainian_data_page = True
            record.fields.update(page.fields)
        return record

    # No MRZ: if this looks like a Ukrainian data page, read what we can — all low confidence.
    if find_anchor(lines, "surname") or find_anchor(lines, "issue"):
        page = read_data_page(lines, engine=engine, image=img, today=today)
        record.ukrainian_data_page = True
        for fid, fv in page.fields.items():
            record.fields[fid] = FieldValue(fv.text, Confidence.LOW, fv.source, fv.note)
        if page.latin_surname:
            record.fields[FieldId.SURNAME] = FieldValue(
                page.latin_surname, Confidence.LOW, Source.DATA_PAGE
            )
        if page.latin_given:
            record.fields[FieldId.GIVEN_NAMES] = FieldValue(
                page.latin_given, Confidence.LOW, Source.DATA_PAGE
            )
        if page.doc_number:
            record.fields[FieldId.DOC_NUMBER] = FieldValue(
                page.doc_number, Confidence.LOW, Source.DATA_PAGE
            )
    return record


def _best_orientation(engine, image, today):
    """Try 0° first; rotate only when no usable MRZ is found. Returns (lines, image, reading)."""
    best: tuple[int, int, list, object, MrzReading | None] | None = None
    for degrees in (0, 180, 90, 270):
        img = rotate(image, degrees)
        lines = engine.read(img)
        reading = read_mrz(engine, img, lines, today)
        score = reading.result.valid_count if reading else -1
        confident = sum(1 for ln in lines if ln.confidence >= 0.8)
        if not _mostly_horizontal(lines):
            confident //= 4  # rotated geometry: strongly prefer an upright orientation
        if best is None or (score, confident) > (best[0], best[1]):
            best = (score, confident, lines, img, reading)
        if reading is not None and reading.result.valid_count > 0:
            # Any valid MRZ check digit proves this orientation is upright: a rotated photo
            # cannot yield one. Don't spend 3 more OCR passes trying other rotations.
            break
        if degrees == 0 and reading is None and _looks_upright(lines):
            break  # readable upright page without MRZ (e.g. MRZ cropped off) — don't rotate
    _, _, lines, img, reading = best
    return lines, img, reading


def _looks_upright(lines) -> bool:
    """Data-page labels found AND text lines run horizontally.

    A sideways photo still yields readable label text (the recognizer rotates tall crops), but
    the layout geometry is rotated, so label->value pairing would be wrong.
    """
    if not _mostly_horizontal(lines):
        return False
    return find_anchor(lines, "surname") is not None or find_anchor(lines, "issue") is not None


def _mostly_horizontal(lines) -> bool:
    long_lines = [ln for ln in lines if len(ln.text) >= 6]
    if not long_lines:
        return False
    wide = sum(1 for ln in long_lines if (ln.x1 - ln.x0) > 1.5 * ln.height)
    return wide >= 0.7 * len(long_lines)


def _page_tokens(lines) -> set[str]:
    """Latin word tokens printed on the page outside the MRZ (for second sightings)."""
    tokens: set[str] = set()
    for ln in lines:
        if is_mrz_candidate(ln.text):
            continue
        for tok in re.split(r"[^A-Z0-9]+", fold_to_latin(ln.text)):
            if tok:
                tokens.add(tok)
    return tokens


def _names_seen(surname: str, given: str, page, tokens: set[str]) -> bool:
    if page is not None and page.latin_surname == surname and page.latin_given == given:
        return True
    words = [w for w in f"{surname} {given}".split() if w]
    return bool(words) and all(w in tokens for w in words)


def _number_seen(number: str, page, tokens: set[str]) -> bool:
    if page is not None and page.doc_number == number:
        return True
    return bool(number) and number in tokens
