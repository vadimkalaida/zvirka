"""«Ретельне сканування»: enhancement + safe merging of several readings."""

from datetime import date

import cv2
import numpy as np

from passcheck.deep_scan import is_complete, merge
from passcheck.models import Confidence, FieldId, FieldValue, PassportRecord, Source
from passcheck.passport import read_passport
from passcheck.passport_ua import (
    _authority_by_content,
    _issue_by_content,
    _place_by_content,
    _restore_place_slash,
)
from zvirka_core.imaging import crop_to_text, flatten_document
from zvirka_core.ocr.engine import OcrLine

H, L = Confidence.HIGH, Confidence.LOW
TODAY = date(2026, 11, 30)


def rec(**fields) -> PassportRecord:
    r = PassportRecord(issuing_state="UKR", doc_format="TD3", mrz_valid=True)
    for k, (text, conf) in fields.items():
        r.fields[FieldId(k)] = FieldValue(text, conf, Source.MRZ)
    return r


# ------------------------------------------------------------------ merging safety


def test_merge_takes_confirmed_value_from_any_reading():
    a = rec(doc_number=("XX000000", L))
    b = rec(doc_number=("XX000000", H))
    assert merge([a, b]).fields[FieldId.DOC_NUMBER].confidence is H


def test_merge_conflicting_confirmed_values_become_uncertain():
    a = rec(authority=("2124", H))
    b = rec(authority=("2174", H))
    assert merge([a, b]).fields[FieldId.AUTHORITY].confidence is L


def test_merge_never_upgrades_by_voting():
    a = rec(surname=("IVANENKO", L))
    b = rec(surname=("IVANENKO", L))
    c = rec(surname=("IVANENKO", L))
    assert merge([a, b, c]).fields[FieldId.SURNAME].confidence is L


def test_merge_native_name_ignores_apostrophe_difference():
    a = rec(native_name=("ТКАЧЕНКО МАР'ЯНА", H))
    b = rec(native_name=("ТКАЧЕНКО МАРЯНА", H))
    assert merge([a, b]).fields[FieldId.NATIVE_NAME].confidence is H


def test_is_complete_requires_all_core_fields_confirmed():
    full = {k.value: ("x", H) for k in FieldId}
    assert is_complete(rec(**full))
    full["doc_number"] = ("x", L)
    assert not is_complete(rec(**full))


# ------------------------------------------------------------------ image helpers


def _on_desk(img):
    h, w = img.shape[:2]
    canvas = np.full((int(h * 1.8), int(w * 1.6), 3), (60, 95, 135), np.uint8)
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    x0, y0 = int(w * 0.25), int(h * 0.3)
    dst = np.float32([[x0 + 20, y0 + 10], [x0 + w - 30, y0], [x0 + w, y0 + h - 15], [x0, y0 + h]])
    m = cv2.getPerspectiveTransform(src, dst)
    page = cv2.warpPerspective(img, m, canvas.shape[1::-1])
    mask = cv2.warpPerspective(np.full((h, w), 255, np.uint8), m, canvas.shape[1::-1])
    return np.where(mask[..., None] > 0, page, canvas)


def test_flatten_document_finds_passport_on_desk(fixture_image):
    img = fixture_image("ua_passport_specimen.jpg")
    flat = flatten_document(_on_desk(img))
    assert flat is not None
    h, w = flat.shape[:2]
    assert 1.25 < w / h < 1.6  # passport-page shaped


def test_flatten_document_none_when_page_fills_photo(fixture_image):
    assert flatten_document(fixture_image("ua_passport_specimen.jpg")) is None


def test_crop_to_text():
    img = np.full((1000, 1500, 3), 255, np.uint8)
    lines = [OcrLine("A", (600, 400, 800, 430), 0.9), OcrLine("B", (600, 500, 900, 530), 0.9)]
    crop = crop_to_text(img, lines)
    assert crop is not None and crop.shape[0] < 300 and crop.shape[1] < 400


def test_deep_scan_on_desk_photo(engine, fixture_image):
    img = _on_desk(fixture_image("ua_passport_specimen.jpg"))
    img = cv2.resize(img, (1400, int(1400 * img.shape[0] / img.shape[1])))
    r = read_passport(engine, img, TODAY, deep=True)
    assert r.mrz_valid
    assert r.fields[FieldId.DOC_NUMBER].text == "XX000000"


# ------------------------------------------------------------------ content fallbacks


def _l(text, y, x=420, conf=0.97):
    return OcrLine(text, (x, y, x + 14 * len(text), y + 26), conf)


def test_issue_date_found_without_label():
    lines = [_l("24 CEP/AUG 91", 400), _l("25 BEP/SEP 13", 560), _l("25 BEP/SEP 23", 630)]
    hit = _issue_by_content(lines, date(1991, 8, 24), date(2023, 9, 25), TODAY)
    assert hit is not None and hit.text == "25 BEP/SEP 13"


def test_issue_date_not_guessed_when_ambiguous():
    lines = [_l("25 BEP/SEP 13", 560), _l("26 BEP/SEP 13", 600)]
    assert _issue_by_content(lines, date(1991, 8, 24), date(2023, 9, 25), TODAY) is None


def test_authority_found_without_label_only_if_unique():
    assert _authority_by_content([_l("8012", 560, x=900), _l("19910824-01234", 410)]).text == "8012"
    assert _authority_by_content([_l("8012", 560), _l("8013", 600)]) is None


def test_place_found_without_label():
    lines = [_l("УКРАЇНА/UKRAINE", 350), _l("М. ЧЕРКАСИ/UKR", 490), _l("ТКАЧЕНКО/TKACHENKO", 210)]
    assert _place_by_content(lines).text == "М. ЧЕРКАСИ/UKR"


def test_place_slash_restored():
    assert _restore_place_slash("М. ПРИМОРСЬКУК") == "М. ПРИМОРСЬК/UKR"
    assert _restore_place_slash("М. КИЇВ/UKR") == "М. КИЇВ/UKR"
