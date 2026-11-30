from datetime import date

import cv2
import numpy as np
import pytest

from passcheck.imaging import rotate
from passcheck.models import Confidence, FieldId
from passcheck.ocr.engine import OcrLine
from passcheck.passport import read_passport
from passcheck.passport_ua import read_data_page

TODAY = date(2026, 11, 30)


def _l(text, x, y, conf=0.95, h=26):
    return OcrLine(text, (x, y, x + 14 * len(text), y + h), conf)


def ua_lines(surname="ІВАНЕНКО/IVANENKO", given="ОЛЕНА/OLENA", issue="13 БЕР/MAR 26",
             authority="8012", place="ЗАПОРІЗЬКА ОБЛ./UKR"):  # fmt: skip
    return [
        _l("Тип/ Type", 420, 100),
        _l("Код держави/ Country code", 580, 100),
        _l("Номер паспорта/ Passport No.", 905, 100),
        _l("P", 420, 140),
        _l("UKR", 585, 140),
        _l("AB123456", 905, 140),
        _l("Прізвище/ Surname", 420, 180),
        _l(surname, 425, 210),
        _l("Ім'я/ Given Names", 420, 250),
        _l(given, 425, 280),
        _l("Стать/ Sex", 420, 460),
        _l("Місце народження/ Place of birth", 585, 460),
        _l("Ж/F", 425, 490),
        _l(place, 590, 490),
        _l("Дата видачі/ Date of issue", 420, 530),
        _l("Орган, що видав/ Authority", 905, 530),
        _l(issue, 425, 560),
        _l(authority, 905, 560),
    ]


def test_synthetic_data_page_fields():
    page = read_data_page(ua_lines(), "IVANENKO", "OLENA", date(2036, 3, 13), today=TODAY)
    f = page.fields
    assert f[FieldId.NATIVE_NAME].text == "ІВАНЕНКО ОЛЕНА"
    assert f[FieldId.NATIVE_NAME].confidence is Confidence.HIGH
    assert f[FieldId.ISSUE_DATE].text == "13.03.2026"
    assert f[FieldId.ISSUE_DATE].confidence is Confidence.HIGH
    assert f[FieldId.AUTHORITY].text == "8012"
    assert f[FieldId.AUTHORITY].confidence is Confidence.HIGH
    assert page.doc_number == "AB123456"
    assert (page.latin_surname, page.latin_given) == ("IVANENKO", "OLENA")


def test_issue_date_inconsistent_with_expiry_is_low_confidence():
    page = read_data_page(ua_lines(), "IVANENKO", "OLENA", date(2034, 7, 25), today=TODAY)
    issue = page.fields[FieldId.ISSUE_DATE]
    assert issue.text == "13.03.2026"  # value still shown
    assert issue.confidence is Confidence.LOW


def test_child_passport_four_year_validity_is_consistent():
    page = read_data_page(ua_lines(), "IVANENKO", "OLENA", date(2030, 3, 13), today=TODAY)
    assert page.fields[FieldId.ISSUE_DATE].confidence is Confidence.HIGH


def test_authority_letter_o_repaired_when_exactly_four_chars():
    page = read_data_page(ua_lines(authority="8O12"), "IVANENKO", "OLENA", None, today=TODAY)
    assert page.fields[FieldId.AUTHORITY].text == "8012"


def test_authority_garbage_is_low_confidence():
    page = read_data_page(ua_lines(authority="8#1"), "IVANENKO", "OLENA", None, today=TODAY)
    assert page.fields[FieldId.AUTHORITY].confidence is Confidence.LOW


def test_place_of_birth_keeps_country_code():
    page = read_data_page(ua_lines(), "IVANENKO", "OLENA", None, today=TODAY)
    assert page.fields[FieldId.PLACE_OF_BIRTH].text == "ЗАПОРІЗЬКА ОБЛ/UKR"


def test_misread_cyrillic_name_is_low_confidence_not_wrong():
    page = read_data_page(
        ua_lines(given="ОЛЕHA/OLENA", surname="IBAHEHKO/IVANENKO"), "IVANENKO", "OLENA", None
    )
    assert page.fields[FieldId.NATIVE_NAME].confidence is Confidence.HIGH  # homoglyphs fold
    page = read_data_page(ua_lines(given="ОПЕНА/OLENA"), "IVANENKO", "OLENA", None)
    assert page.fields[FieldId.NATIVE_NAME].confidence is Confidence.LOW  # real misread


# ------------------------------------------------------------------ full passport images


def _expect_specimen(record):
    f = record.fields
    assert record.mrz_valid and record.ukrainian_data_page
    assert f[FieldId.SURNAME].text == "TKACHENKO"
    assert f[FieldId.GIVEN_NAMES].text == "MARIANA"
    assert f[FieldId.DOC_NUMBER].text == "XX000000"
    assert f[FieldId.NATIVE_NAME].text == "ТКАЧЕНКО МАР'ЯНА"
    assert f[FieldId.ISSUE_DATE].text == "25.09.2013"
    for fid in (FieldId.SURNAME, FieldId.GIVEN_NAMES, FieldId.DOC_NUMBER, FieldId.BIRTH_DATE,
                FieldId.EXPIRY_DATE, FieldId.NATIVE_NAME, FieldId.ISSUE_DATE):  # fmt: skip
        assert f[fid].confidence is Confidence.HIGH, fid
    assert f[FieldId.AUTHORITY].confidence is Confidence.LOW  # specimen prints "XXXX"


def test_specimen_passport_full_record(engine, fixture_image):
    _expect_specimen(read_passport(engine, fixture_image("ua_passport_specimen.jpg"), TODAY))


@pytest.mark.parametrize("degrees", [90, 180, 270])
def test_rotated_specimen_found_by_rotation_search(engine, fixture_image, degrees):
    img = rotate(fixture_image("ua_passport_specimen.jpg"), degrees)
    _expect_specimen(read_passport(engine, img, TODAY))


@pytest.mark.parametrize("width", [1100, 900, 700, 550])
def test_lower_resolution_specimen_still_finds_cyrillic_name(engine, fixture_image, width):
    """Regression: at lower resolution the italic English label 'Surname' reads as 'Sигпате';
    the Ukrainian half of the label ('Прізвище') must still locate the name."""
    img = fixture_image("ua_passport_specimen.jpg")
    img = cv2.resize(img, (width, int(width * img.shape[0] / img.shape[1])),
                     interpolation=cv2.INTER_AREA)  # fmt: skip
    record = read_passport(engine, img, TODAY)
    native = record.fields[FieldId.NATIVE_NAME]
    assert native.text.replace("'", "") == "ТКАЧЕНКО МАРЯНА"
    assert native.confidence is Confidence.HIGH
    assert record.fields[FieldId.ISSUE_DATE].text == "25.09.2013"


def test_label_found_by_ukrainian_half_when_english_half_garbled():
    lines = ua_lines()
    lines[6] = _l("Призвище/Sигпате", 420, 180)  # real OCR output at 900 px width
    page = read_data_page(lines, "IVANENKO", "OLENA", None, today=TODAY)
    assert page.fields[FieldId.NATIVE_NAME].text == "ІВАНЕНКО ОЛЕНА"


def test_foreign_id_card_mrz_only(engine, fixture_image):  # covers AE4
    record = read_passport(engine, fixture_image("pol_id_card_synthetic.png"), TODAY)
    assert record.doc_format == "TD1" and record.issuing_state == "POL"
    assert record.mrz_valid and not record.ukrainian_data_page
    assert record.fields[FieldId.SURNAME].text == "KOWALSKA"
    for fid in (FieldId.NATIVE_NAME, FieldId.ISSUE_DATE, FieldId.AUTHORITY):
        assert fid not in record.fields


def test_blank_image_unreadable(engine):  # covers AE5
    record = read_passport(engine, np.full((700, 1000, 3), 255, np.uint8), TODAY)
    assert not record.readable


def test_heavily_blurred_passport_unreadable_or_low(engine, fixture_image):  # covers AE5
    img = cv2.GaussianBlur(fixture_image("ua_passport_specimen.jpg"), (61, 61), 25)
    record = read_passport(engine, img, TODAY)
    assert all(v.confidence is not Confidence.HIGH for v in record.fields.values())


def test_missing_value_line_never_takes_next_fields_value():
    # Real eval case: surname value not detected -> must not return the given-name line.
    lines = [ln for ln in ua_lines() if not ln.text.startswith("ІВАНЕНКО")]
    page = read_data_page(lines, "IVANENKO", "OLENA", None, today=TODAY)
    assert page.latin_surname is None
    assert page.latin_given == "OLENA"


def test_label_with_shch_misread_as_sh_is_found():
    lines = ua_lines()
    lines[6] = _l("Призвише/ Suтаme", 420, 180)  # real eval OCR output
    page = read_data_page(lines, "IVANENKO", "OLENA", None, today=TODAY)
    assert page.latin_surname == "IVANENKO"


def test_official_web_specimen_low_resolution(engine, fixture_image):
    """Official Ukrainian specimen as published on the web (900x450). Its printed Latin given
    name is MARYANA while the MRZ says MARIANA: MRZ + transliterated Cyrillic agree (2 of 3)."""
    record = read_passport(engine, fixture_image("ua_passport_specimen_web.png"), TODAY)
    f = record.fields
    assert record.mrz_valid
    assert (f[FieldId.SURNAME].text, f[FieldId.GIVEN_NAMES].text) == ("TKACHENKO", "MARIANA")
    assert f[FieldId.GIVEN_NAMES].confidence is Confidence.HIGH
    assert f[FieldId.NATIVE_NAME].text == "ТКАЧЕНКО МАР'ЯНА"
    assert f[FieldId.ISSUE_DATE].text == "25.09.2013"
