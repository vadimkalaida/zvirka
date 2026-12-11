from pathlib import Path

import numpy as np
import pytest

from passcheck.ds160 import extract_from_images, extract_from_ocr, extract_from_text
from passcheck.models import FieldId
from zvirka_core.ocr.engine import OcrLine

FIXTURES = Path(__file__).parent / "fixtures"
PRIVATE = Path(__file__).resolve().parents[3] / "samples" / "private"

SPECIMEN_EXPECTED = {
    FieldId.SURNAME: "TKACHENKO",
    FieldId.GIVEN_NAMES: "MARIANA",
    FieldId.NATIVE_NAME: "ТКАЧЕНКО МАР'ЯНА",
    FieldId.SEX: "FEMALE",
    FieldId.BIRTH_DATE: "24 AUGUST 1991",
    FieldId.PLACE_OF_BIRTH: "KYIV, KYIV REG, UKRAINE",
    FieldId.NATIONALITY: "UKRAINE",
    FieldId.DOC_NUMBER: "XX000000",
    FieldId.ISSUING_COUNTRY: "UKRAINE",
    FieldId.AUTHORITY: "XXXX",
    FieldId.ISSUE_DATE: "25 SEPTEMBER 2013",
    FieldId.EXPIRY_DATE: "25 SEPTEMBER 2023",
}


def _line(text, x, y, h=30):
    return OcrLine(text, (x, y, x + 12 * len(text), y + h), 0.99)


def test_specimen_screenshots_extract_all_fields(engine, fixture_image):
    imgs = [
        fixture_image("ds160_specimen_personal.png"),
        fixture_image("ds160_specimen_passport.png"),
    ]
    record = extract_from_images(engine, imgs)
    assert record.fields == SPECIMEN_EXPECTED
    assert record.conflicts == {}


@pytest.mark.parametrize("scale", [0.5, 0.6])
def test_half_size_screenshots_read_like_full_size(engine, fixture_image, scale):
    # Real case: screenshots pasted at about half size, rows ~1 line height apart.
    import cv2

    imgs = [
        cv2.resize(fixture_image(n), None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        for n in ("ds160_specimen_personal.png", "ds160_specimen_passport.png")
    ]
    assert extract_from_images(engine, imgs).fields == SPECIMEN_EXPECTED


def test_screenshot_and_paste_paths_agree(engine, fixture_image):  # covers AE6
    imgs = [
        fixture_image("ds160_specimen_personal.png"),
        fixture_image("ds160_specimen_passport.png"),
    ]
    from_images = extract_from_images(engine, imgs)
    from_text = extract_from_text((FIXTURES / "ds160_specimen_paste.txt").read_text("utf-8"))
    assert from_images.fields == from_text.fields


def test_wrapped_value_joined_with_single_space():
    lines = [
        _line("Country/Region of Birth:", 60, 560),
        _line("ZAPORIZHZHIA, ZAPORIZHZHIA REG,", 730, 545),
        _line("UKRAINE", 730, 590),
        _line("Country/Region of Origin (Nationality):", 60, 650),
        _line("UKRAINE", 730, 650),
    ]
    r = extract_from_ocr(lines)
    assert r.fields[FieldId.PLACE_OF_BIRTH] == "ZAPORIZHZHIA, ZAPORIZHZHIA REG, UKRAINE"
    assert r.fields[FieldId.NATIONALITY] == "UKRAINE"


def test_multiline_question_label_does_not_shift_neighbors():
    lines = [
        _line("Country/Region of Origin (Nationality):", 60, 650),
        _line("UKRAINE", 730, 650),
        _line("Do you hold or have you held any", 60, 710),
        _line("nationality other than the one indicated", 60, 750),
        _line("NO", 730, 750),
        _line("above on nationality?", 60, 790),
        _line("National Identification Number:", 60, 1146),
        _line("90010112345", 730, 1149),
    ]
    r = extract_from_ocr(lines)
    assert r.fields == {FieldId.NATIONALITY: "UKRAINE"}


def test_page_heading_above_first_row_is_not_part_of_the_value():
    # Measured on a half-size screenshot: the heading sits 0.55 line heights above the first row.
    lines = [
        _line("Edit Personal Information", 730, 2, h=19),
        _line("Name Provided:", 60, 22, h=19),
        _line("IVANENKO, OLENA", 730, 23, h=19),
    ]
    f = extract_from_ocr(lines).fields
    assert f == {FieldId.SURNAME: "IVANENKO", FieldId.GIVEN_NAMES: "OLENA"}


def test_tall_two_line_label_below_does_not_cut_off_the_value():
    # Measured on a half-size screenshot: the next question's box spans two text lines, and a
    # window end derived from its height fell 1.3 px above the expiry value.
    lines = [
        _line("Expiration Date:", 60, 208, h=19),
        _line("13 MARCH 2036", 730, 208, h=19),
        _line("Have you ever lost a passport or had one", 60, 224, h=33),
        _line("stolen?", 60, 244, h=19),
    ]
    assert extract_from_ocr(lines).fields == {FieldId.EXPIRY_DATE: "13 MARCH 2036"}


def test_unrecognized_label_row_ends_the_field_above():
    # Measured OCR on an enlarged screenshot: the nationality question came out in fragments no
    # label matches, and its "NO" was glued onto the nationality ("UKRAINE NO").
    lines = [
        _line("Country/Region of Origin", 60, 425),
        _line("UKRAINE", 730, 441),
        _line("(Nationality):", 60, 460),
        _line("Do you hold or have you held", 60, 508),
        _line("other than the", 60, 537),
        _line("NO", 730, 550),
        _line("dicated above on", 60, 567),
        _line("National Identification Number:", 60, 649),
        _line("1234567890", 730, 664),
    ]
    assert extract_from_ocr(lines).fields == {FieldId.NATIONALITY: "UKRAINE"}


def test_buttons_below_last_field_are_not_absorbed():
    lines = [
        _line("Expiration Date:", 60, 820),
        _line("13 MARCH 2036", 1020, 820),
        _line("Back:", 127, 1210),
        _line("Save", 966, 1210),
    ]
    assert extract_from_ocr(lines).fields == {FieldId.EXPIRY_DATE: "13 MARCH 2036"}


def test_small_screenshot_rows_do_not_take_the_previous_rows_value():
    # Geometry measured on a real review page pasted at half size: rows only ~1.05 line heights
    # apart. The value of the row above ("MARRIED", "UKRAINE", the issue date) was glued onto
    # the next field because neighbouring label windows overlapped.
    rows = [("Sex:", "FEMALE"), ("Marital Status:", "MARRIED"), ("Date of Birth:", "17 MAY 1988"),
            ("Country/Region where issued:", "UKRAINE"), ("Issuance Date:", "13 MARCH 2026"),
            ("Expiration Date:", "13 MARCH 2036")]  # fmt: skip
    lines = []
    for i, (label, value) in enumerate(rows):
        y = 100 + 21 * i
        lines += [_line(label, 20, y, h=20), _line(value, 420, y, h=20)]
    assert extract_from_ocr(lines).fields == {
        FieldId.SEX: "FEMALE",
        FieldId.BIRTH_DATE: "17 MAY 1988",
        FieldId.ISSUE_DATE: "13 MARCH 2026",
        FieldId.EXPIRY_DATE: "13 MARCH 2036",
    }


def test_image_without_ds160_labels_yields_empty_record(engine, fixture_image):
    record = extract_from_images(engine, [fixture_image("ua_passport_specimen.jpg")])
    assert record.empty


def test_blank_image_yields_empty_record(engine):
    assert extract_from_images(engine, [np.full((300, 600, 3), 255, np.uint8)]).empty


@pytest.mark.skipif(not (PRIVATE / "ds160_personal.png").exists(), reason="no private samples")
def test_private_real_screenshots(engine):
    import cv2

    imgs = [cv2.imread(str(PRIVATE / n)) for n in ("ds160_personal.png", "ds160_passport.png")]
    record = extract_from_images(engine, imgs)
    assert len(record.fields) == 12
    assert record.conflicts == {}
