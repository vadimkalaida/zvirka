"""Passport/ID image -> PassportRecord (MRZ + data page, per-field confidence)."""

from __future__ import annotations

import re
from datetime import date

from rapidfuzz.distance import Levenshtein

from zvirka_core.imaging import rotate
from zvirka_core.normalize import fold_to_latin, to_mrz_name, transliterate_ua

from .models import Confidence, FieldId, FieldValue, PassportRecord, Source
from .mrz import MrzReading, is_mrz_candidate, read_mrz, to_fields
from .passport_ua import (
    _same_latin,
    has_ukrainian_labels,
    looks_like_ua_data_page,
    read_data_page,
    resolve_native_name,
)


def read_passport(engine, image, today: date | None = None, deep: bool = False) -> PassportRecord:
    """Read a passport/ID photo. `deep=True` is the slower «Ретельне сканування»: the photo is
    also straightened and enhanced, re-read several times, and the readings merged safely."""
    lines, img, reading = _best_orientation(engine, image, today)
    record = assemble(engine, lines, img, reading, today)
    if deep:
        from .deep_scan import deep_read

        record = deep_read(engine, img, lines, record, today)
    return record


def merge_sex(mrz: FieldValue, printed: FieldValue) -> FieldValue:
    """MRZ letter + printed "Ж/F": agreement makes it certain, a disagreement makes it a check.

    The MRZ sex letter has no check digit, so the printed field is its only second sighting.
    """
    mrz_sure = mrz.confidence is Confidence.HIGH
    if mrz.text == printed.text:
        sure = mrz_sure or printed.confidence is Confidence.HIGH
        return FieldValue(mrz.text, Confidence.HIGH if sure else Confidence.LOW, Source.MRZ)
    if mrz.text == "X" and mrz_sure:
        return mrz  # "<" (unspecified) in the MRZ is what the document officially says
    if mrz.text in ("M", "F"):
        # A clearly read MRZ letter is kept but flagged; a guessed one that the page
        # contradicts is no reading at all.
        return FieldValue(mrz.text if mrz_sure else "?", Confidence.LOW, Source.MRZ)
    return FieldValue(printed.text, printed.confidence, Source.DATA_PAGE)  # MRZ letter unreadable


def assemble(engine, lines, img, reading, today) -> PassportRecord:
    """Build a PassportRecord from one OCR pass over one (already upright) image."""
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
            read_data_page(
                lines,
                res.surname,
                res.given_names,
                res.expiry_date,
                engine,
                img,
                today,
                mrz_birth=res.birth_date,
            )  # fmt: skip
            if ukrainian
            else None
        )
        if page is not None:
            (surname, given), names_confirmed = _resolve_names_ua(res, page)
        else:
            surname, given = res.surname, res.given_names
            names_confirmed = reading.recognizers_agree_on_names or _names_seen(
                surname, given, page_text_tokens
            )
        number_confirmed = reading.recognizers_agree_on_number or _number_seen(
            res.doc_number, page, page_text_tokens
        )
        record.fields.update(to_fields(res, names_confirmed, number_confirmed))
        if page is not None and FieldId.SEX in page.fields:
            record.fields[FieldId.SEX] = merge_sex(
                record.fields[FieldId.SEX], page.fields.pop(FieldId.SEX)
            )
        if page is not None:
            record.ukrainian_data_page = True
            if (surname, given) != (res.surname, res.given_names):
                # Names taken from the data page (2-of-3 agreement): re-verify Cyrillic with them.
                conf = Confidence.HIGH if names_confirmed else Confidence.LOW
                record.fields[FieldId.SURNAME] = FieldValue(surname, conf, Source.DATA_PAGE)
                record.fields[FieldId.GIVEN_NAMES] = FieldValue(given, conf, Source.DATA_PAGE)
                native = resolve_native_name(page, surname, given, engine, img)
                if native is not None:
                    page.fields[FieldId.NATIVE_NAME] = native
            record.fields.update(page.fields)
        return record

    # No MRZ: if this looks like a Ukrainian data page, read what we can — all low confidence.
    # Labels first; on a blurred page whose labels are unreadable, values found by their shape.
    if _is_ua_page(lines):
        page = read_data_page(lines, engine=engine, image=img, today=today, by_shape=True)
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
        # Fields the MRZ would have given, read from their printed copies instead.
        for fid, fv in ((FieldId.BIRTH_DATE, page.birth), (FieldId.EXPIRY_DATE, page.expiry),
                        (FieldId.NATIONALITY, page.nationality)):  # fmt: skip
            if fv is not None:
                record.fields[fid] = fv
        # A data page with Ukrainian labels is issued by Ukraine; the printed «Код держави» is a
        # second sighting (and the only one that could ever say otherwise). Labels alone with
        # nothing read (e.g. a passport cover) stay "unreadable".
        if record.fields:
            code = page.country_code.text if page.country_code else "UKR"
            record.fields[FieldId.ISSUING_COUNTRY] = FieldValue(
                code, Confidence.LOW, Source.DATA_PAGE
            )
    return record


def _best_orientation(engine, image, today):
    """Try 0° first; rotate only when no usable MRZ is found. Returns (lines, image, reading)."""
    best: tuple[int, int, list, object, MrzReading | None] | None = None
    for degrees in (0, 180, 90, 270):
        img = rotate(image, degrees)
        lines = engine.read(img)
        reading = read_mrz(engine, img, lines, today)
        score = reading.result.core_valid if reading else -1
        confident = sum(1 for ln in lines if ln.confidence >= 0.8)
        if not _mostly_horizontal(lines):
            confident //= 4  # rotated geometry: strongly prefer an upright orientation
        if best is None or (score, confident) > (best[0], best[1]):
            best = (score, confident, lines, img, reading)
        if reading is not None and reading.result.plausible:
            # Valid check digits on number/birth/expiry prove this orientation is upright: a
            # rotated photo cannot yield them. Don't spend 3 more OCR passes on other rotations.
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
    return _is_ua_page(lines)


def _is_ua_page(lines) -> bool:
    """A Ukrainian data page: its labels are readable, or (blur) its values' shapes say so."""
    return has_ukrainian_labels(lines) or looks_like_ua_data_page(lines)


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


def _names_seen(surname: str, given: str, tokens: set[str]) -> bool:
    """Non-Ukrainian documents: every name word is also printed on the page.

    An empty given name means the MRZ '<<' separator was probably misread (the given name
    ended up inside the surname), so such a split is never confirmed this way."""
    if not given:
        return False
    words = [w for w in f"{surname} {given}".split() if w]
    return bool(words) and all(w in tokens for w in words)


def _resolve_names_ua(res, page) -> tuple[tuple[str, str], bool]:
    """Latin names for Ukrainian passports by 2-of-3 agreement between independent readings:
    the MRZ, the printed Latin name, and the official transliteration of the printed Cyrillic.

    Guards against a mangled MRZ separator ('<<' read as '<' or 'K<'), which would otherwise
    shift the given name into the surname while both recognizers agree on the same mistake.
    """
    mrz = (res.surname, res.given_names)
    viz = (page.latin_surname, page.latin_given)
    if not all(viz):
        cyr_lat = (transliterate_ua(page.cyr_surname or ""), transliterate_ua(page.cyr_given or ""))
        both = _same_latin(mrz[0], cyr_lat[0]) and _same_latin(mrz[1], cyr_lat[1])
        return mrz, both
    if _same_latin(mrz[0], viz[0]) and _same_latin(mrz[1], viz[1]):
        return mrz, True
    cyr_lat = (transliterate_ua(page.cyr_surname or ""), transliterate_ua(page.cyr_given or ""))
    if _same_latin(mrz[0], cyr_lat[0]) and _same_latin(mrz[1], cyr_lat[1]):
        # MRZ and the official transliteration of the Cyrillic agree; the printed Latin name may
        # legitimately differ (e.g. the official specimen prints MARYANA, MRZ says MARIANA).
        return mrz, True
    viz_form = f"{to_mrz_name(viz[0])}<<{to_mrz_name(viz[1])}"
    mrz_field = res.lines[0][5:].rstrip("<") if res.doc_format == "TD3" else ""
    mrz_close = Levenshtein.distance(mrz_field, viz_form, score_cutoff=3) <= 2
    if mrz_close and _same_latin(cyr_lat[0], viz[0]) and _same_latin(cyr_lat[1], viz[1]):
        return viz, True
    return mrz, False


def _number_seen(number: str, page, tokens: set[str]) -> bool:
    if page is not None and page.doc_number == number:
        return True
    return bool(number) and number in tokens
