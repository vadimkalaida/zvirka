"""Field-by-field comparison of a DS-160 record against a passport record.

Status rules (see plan, High-Level Technical Design):
  * DS-160 value missing / conflicting      -> CHECK
  * passport value missing                  -> CHECK (not on this document / unreadable)
  * MRZ check digit failed                  -> CHECK (never MATCH, AE3)
  * equal after format normalization        -> MATCH (low-confidence reading that equals the
                                               independently typed DS-160 value counts too)
  * different and passport value confident  -> MISMATCH
  * different and passport value uncertain  -> CHECK
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import date, datetime

from zvirka_core.countries import country_matches, display_name
from zvirka_core.normalize import (
    norm_authority,
    norm_cyrillic_name,
    norm_doc_number,
    norm_sex,
    parse_ds160_date,
    to_mrz_name,
    transliterate_ua,
)
from zvirka_core.places import PlaceOutcome, compare_places

from .models import (
    FIELD_ORDER,
    CheckResult,
    Confidence,
    Ds160Record,
    FieldId,
    FieldResult,
    FieldValue,
    PassportRecord,
    Reason,
    Status,
    Verdict,
)

DATA_PAGE_FIELDS = {FieldId.NATIVE_NAME, FieldId.ISSUE_DATE, FieldId.AUTHORITY,
                    FieldId.PLACE_OF_BIRTH}  # fmt: skip


def compare(ds: Ds160Record, pp: PassportRecord) -> CheckResult:
    if not pp.readable:
        return CheckResult(Verdict.PASSPORT_UNREADABLE)
    if ds.empty:
        return CheckResult(Verdict.NO_DS160_FIELDS)
    rows = []
    for fid in FIELD_ORDER:
        row = _compare_field(fid, ds, pp)
        if row is not None:
            rows.append(row)
    return CheckResult(_verdict(rows), tuple(rows))


def _verdict(rows: list[FieldResult]) -> Verdict:
    statuses = {r.status for r in rows}
    if Status.MISMATCH in statuses:
        return Verdict.HAS_MISMATCH
    if Status.CHECK in statuses:
        return Verdict.NEEDS_REVIEW
    return Verdict.ALL_MATCH


def _compare_field(fid: FieldId, ds: Ds160Record, pp: PassportRecord) -> FieldResult | None:
    pv = pp.fields.get(fid)
    shown_pp = _display_passport(fid, pv)

    if fid in ds.conflicts:
        return FieldResult(fid, " / ".join(ds.conflicts[fid]), shown_pp, Status.CHECK,
                           Reason.DS160_CONFLICT)  # fmt: skip
    dv = ds.fields.get(fid)
    if dv is None and pv is None:
        return None  # nothing on either side: no row
    if dv is None:
        return FieldResult(fid, None, shown_pp, Status.CHECK, Reason.NOT_IN_DS160)
    if pv is None:
        reason = (
            Reason.NOT_ON_DOCUMENT
            if fid in DATA_PAGE_FIELDS and not pp.ukrainian_data_page
            else Reason.UNREADABLE
        )
        return FieldResult(fid, dv, None, Status.CHECK, reason)
    if pv.confidence is Confidence.FAILED:
        return FieldResult(fid, dv, shown_pp, Status.CHECK, Reason.CHECK_DIGIT_FAILED)

    special = _SPECIAL.get(fid)
    if special is not None:
        return special(fid, dv, pv, pp, shown_pp)

    to_norm = _NORMALIZERS[fid]
    d_norm, p_norm = to_norm(dv, "ds"), to_norm(pv.text, "pp")
    if d_norm is None:
        return FieldResult(fid, dv, shown_pp, Status.CHECK, Reason.UNPARSEABLE_DS160)
    if p_norm is None:
        return FieldResult(fid, dv, shown_pp, Status.CHECK, Reason.UNREADABLE)
    return _decide(fid, dv, shown_pp, d_norm == p_norm, pv.confidence)


def _decide(fid, dv, shown_pp, equal: bool, confidence: Confidence, reason=None) -> FieldResult:
    if equal:
        return FieldResult(fid, dv, shown_pp, Status.MATCH)
    if confidence is Confidence.HIGH:
        return FieldResult(fid, dv, shown_pp, Status.MISMATCH, reason)
    return FieldResult(fid, dv, shown_pp, Status.CHECK, reason or Reason.UNREADABLE)


# ------------------------------------------------------------------ normalizers


def _date_norm(kind_ds: Callable[[str], date | None]):
    def norm(value: str, side: str) -> date | None:
        if side == "ds":
            return kind_ds(value)
        try:
            return datetime.strptime(value, "%d.%m.%Y").date()
        except ValueError:
            return None

    return norm


def _name_norm(value: str, side: str) -> str | None:
    return to_mrz_name(value) or None


def _sex_norm(value: str, side: str) -> str | None:
    return norm_sex(value)


def _doc_norm(value: str, side: str) -> str | None:
    return norm_doc_number(value) or None


def _authority_norm(value: str, side: str) -> str | None:
    return norm_authority(value) or re.sub(r"\s", "", value.upper()) or None


_NORMALIZERS = {
    FieldId.SURNAME: _name_norm,
    FieldId.GIVEN_NAMES: _name_norm,
    FieldId.SEX: _sex_norm,
    FieldId.BIRTH_DATE: _date_norm(parse_ds160_date),
    FieldId.EXPIRY_DATE: _date_norm(parse_ds160_date),
    FieldId.ISSUE_DATE: _date_norm(parse_ds160_date),
    FieldId.DOC_NUMBER: _doc_norm,
    FieldId.AUTHORITY: _authority_norm,
}


# ------------------------------------------------------------------ special fields


def _names(fid, dv, pv: FieldValue, pp: PassportRecord, shown_pp) -> FieldResult:
    d, p = _name_norm(dv, "ds"), _name_norm(pv.text, "pp")
    if d is None:
        return FieldResult(fid, dv, shown_pp, Status.CHECK, Reason.UNPARSEABLE_DS160)
    if pp.name_truncated and d != p and p and d.startswith(p):
        return FieldResult(fid, dv, shown_pp, Status.CHECK, Reason.NAME_TRUNCATED)
    return _decide(fid, dv, shown_pp, d == p, pv.confidence)


def _native_name(fid, dv, pv: FieldValue, pp: PassportRecord, shown_pp) -> FieldResult:
    """Identical -> MATCH. Different: our reading is MRZ-consistent -> MISMATCH, else CHECK.

    Apostrophes are ignored: OCR often drops them (МАР'ЯНА -> МАРЯНА) and they are not letters
    (the MRZ and the official transliteration drop them too).
    """
    d = norm_cyrillic_name(dv).replace("'", "")
    p = norm_cyrillic_name(pv.text).replace("'", "")
    if not d:
        return FieldResult(fid, dv, shown_pp, Status.CHECK, Reason.UNPARSEABLE_DS160)
    if d != p and transliterate_ua(d) == transliterate_ua(p):
        # The difference is invisible to transliteration (e.g. І/Ї mid-word, both "I"), so the
        # MRZ cannot tell which reading is right: the user must look.
        return FieldResult(fid, dv, shown_pp, Status.CHECK, Reason.UNREADABLE)
    return _decide(fid, dv, shown_pp, d == p, pv.confidence)


def _country(fid, dv, pv: FieldValue, pp: PassportRecord, shown_pp) -> FieldResult:
    verdict = country_matches(dv, pv.text)
    if verdict is None:
        return FieldResult(fid, dv, shown_pp, Status.CHECK, Reason.UNPARSEABLE_DS160)
    return _decide(fid, dv, shown_pp, verdict, pv.confidence)


def _place(fid, dv, pv: FieldValue, pp: PassportRecord, shown_pp) -> FieldResult:
    """Gazetteer-backed comparison (see places.py).

    MISMATCH only when both sides are real, known, different places/regions and the passport
    reading is confident; anything undecidable is "check by eye".
    """
    outcome = compare_places(pv.text, dv)
    if outcome is PlaceOutcome.MATCH:
        return FieldResult(fid, dv, shown_pp, Status.MATCH)
    if outcome is PlaceOutcome.REGION_MATCH:
        return FieldResult(fid, dv, shown_pp, Status.MATCH, Reason.PLACE_REGION_MATCH)
    if outcome is PlaceOutcome.DS160_REGION_INCONSISTENT:
        return FieldResult(fid, dv, shown_pp, Status.CHECK, Reason.PLACE_DS160_REGION)
    if outcome is PlaceOutcome.MISMATCH and pv.confidence is Confidence.HIGH:
        return FieldResult(fid, dv, shown_pp, Status.MISMATCH)
    if outcome is PlaceOutcome.MISMATCH:
        return FieldResult(fid, dv, shown_pp, Status.CHECK, Reason.UNREADABLE)
    return FieldResult(fid, dv, shown_pp, Status.CHECK, Reason.PLACE_UNKNOWN)


_SPECIAL = {
    FieldId.SURNAME: _names,
    FieldId.GIVEN_NAMES: _names,
    FieldId.NATIVE_NAME: _native_name,
    FieldId.NATIONALITY: _country,
    FieldId.ISSUING_COUNTRY: _country,
    FieldId.PLACE_OF_BIRTH: _place,
}


# ------------------------------------------------------------------ display


def _display_passport(fid: FieldId, pv: FieldValue | None) -> str | None:
    if pv is None:
        return None
    if fid in (FieldId.NATIONALITY, FieldId.ISSUING_COUNTRY):
        name = display_name(pv.text)
        return f"{name} ({pv.text})" if name != pv.text else pv.text
    if fid is FieldId.SEX:
        return {"F": "F (жін.)", "M": "M (чол.)"}.get(pv.text, pv.text)
    return pv.text
