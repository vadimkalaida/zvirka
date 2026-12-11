"""«Ретельне сканування»: slower, more thorough passport reading for poor photos.

The photo is straightened (or cropped to its text), enhanced in several ways (contrast,
sharpening, enlarging) and re-read. Readings are merged field by field with the SAME safety
rules as a normal check:

  * a field gets a confident value only from a reading that passed its checks (check digits,
    transliteration, 10-year validity, ...);
  * if two readings give DIFFERENT confident values, the field becomes uncertain (check by eye);
  * nothing is ever "upgraded" to confident by voting alone.

So the deep scan can recover fields a normal check missed, but it does not add new risk of a
wrong ✅. It is just slower (several OCR passes).
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date

import numpy as np

from zvirka_core.imaging import clahe, crop_to_text, flatten_document, sharpen, upscale_to_width

from .models import Confidence, FieldId, FieldValue, PassportRecord
from .mrz import read_mrz

# Fields the data page provides on Ukrainian passports (authority is often a placeholder on
# specimens, so it does not block an early stop).
_MRZ_FIELDS = (
    FieldId.SURNAME,
    FieldId.GIVEN_NAMES,
    FieldId.DOC_NUMBER,
    FieldId.BIRTH_DATE,
    FieldId.EXPIRY_DATE,
    FieldId.SEX,
    FieldId.NATIONALITY,
    FieldId.ISSUING_COUNTRY,
)
_UA_FIELDS = (FieldId.NATIVE_NAME, FieldId.ISSUE_DATE, FieldId.PLACE_OF_BIRTH)  # fmt: skip


def variants(img: np.ndarray, lines) -> Iterator[tuple[str, np.ndarray]]:
    """Improved versions of an upright passport photo, most promising first."""
    page = flatten_document(img)
    name = "flattened"
    if page is None:
        page, name = crop_to_text(img, lines), "text-crop"
    if page is None:
        page, name = img, "original"
    page = upscale_to_width(page)
    yield name, page
    yield f"{name}+contrast", clahe(page)
    yield f"{name}+sharpen", sharpen(page)
    yield f"{name}+contrast+sharpen", sharpen(clahe(page))
    if name != "original":
        yield "original+contrast", clahe(upscale_to_width(img))


def is_complete(rec: PassportRecord) -> bool:
    if not rec.mrz_valid:
        return False
    needed = _MRZ_FIELDS + (_UA_FIELDS if rec.ukrainian_data_page else ())
    return all(
        fid in rec.fields and rec.fields[fid].confidence is Confidence.HIGH for fid in needed
    )


def _key(fid: FieldId, fv: FieldValue) -> str:
    text = fv.text.upper().strip()
    if fid is FieldId.NATIVE_NAME:
        text = text.replace("'", "")
    return " ".join(text.split())


def merge(records: list[PassportRecord]) -> PassportRecord:
    """Field-by-field merge with conflict detection (see module docstring)."""
    readable = [r for r in records if r.readable]
    if not readable:
        return records[0]

    def rank(r: PassportRecord):
        high = sum(1 for v in r.fields.values() if v.confidence is Confidence.HIGH)
        return (r.mrz_valid, high)

    base = max(readable, key=rank)
    out = PassportRecord(
        issuing_state=base.issuing_state,
        doc_format=base.doc_format,
        mrz_valid=any(r.mrz_valid for r in readable),
        ukrainian_data_page=any(r.ukrainian_data_page for r in readable),
        name_truncated=base.name_truncated,
    )
    for fid in FieldId:
        values = [r.fields[fid] for r in readable if fid in r.fields]
        if not values:
            continue
        confident = [v for v in values if v.confidence is Confidence.HIGH]
        if len({_key(fid, v) for v in confident}) == 1:
            out.fields[fid] = confident[0]
        elif confident:  # readings disagree: the user must look
            first = base.fields.get(fid, confident[0])
            out.fields[fid] = FieldValue(first.text, Confidence.LOW, first.source, first.note)
        else:
            low = [v for v in values if v.confidence is Confidence.LOW]
            out.fields[fid] = base.fields.get(fid) or (low or values)[0]
    return out


def deep_read(engine, img: np.ndarray, lines, first: PassportRecord, today: date | None):
    """Re-read improved versions of an already upright photo; stop once everything is confirmed."""
    from .passport import assemble

    records = [first]
    if is_complete(first):
        return first
    for _name, variant in variants(img, lines):
        v_lines = engine.read(variant)
        reading = read_mrz(engine, variant, v_lines, today)
        records.append(assemble(engine, v_lines, variant, reading, today))
        merged = merge(records)
        if is_complete(merged):
            return merged
    return merge(records)
