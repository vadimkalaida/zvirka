from datetime import date

import cv2
import numpy as np
import pytest

from passcheck.models import Confidence, FieldId
from passcheck.passport import read_passport
from passcheck.passport_ua import read_data_page
from zvirka_core.imaging import rotate
from zvirka_core.ocr.engine import OcrLine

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


# ------------------------------------------------------------------ cropped page (no MRZ)
# Real case: the client photographed only the data-page text — no portrait, no MRZ lines.
# Everything printed on the page must still be read (as LOW: no check digits protect it).


def cropped_lines(surname="ІВАНЕНКО/IVANENKO", sex="Ж/F", nationality="УКРАЇНА/UKRAINE",
                  code="UKR"):  # fmt: skip
    lines = [ln for ln in ua_lines(surname=surname) if ln.text not in ("Ж/F", "UKR")]
    return lines + [
        _l(code, 585, 140),
        _l("Громадянство/ Nationality", 420, 320),
        _l(nationality, 425, 350),
        _l("Дата народження/ Date of birth", 420, 390),
        _l("Запис №/ Record No.", 905, 390),
        _l("17 ТРА/MAY 88", 425, 420),
        _l("19880517-01234", 905, 420),
        _l(sex, 425, 490),
        _l("Дата закінчення строку дії/ Date of expiry", 420, 600),
        _l("Підпис пред'явника/ Holder's signature", 905, 600),
        _l("13 БЕР/MAR 36", 425, 630),
    ]


def _no_mrz(lines):
    from passcheck.passport import assemble

    return assemble(None, lines, None, None, TODAY)


def test_cropped_page_reads_birth_expiry_nationality_and_issuing_country():
    f = _no_mrz(cropped_lines()).fields
    assert f[FieldId.BIRTH_DATE].text == "17.05.1988"
    assert f[FieldId.EXPIRY_DATE].text == "13.03.2036"
    assert f[FieldId.NATIONALITY].text == "UKR"
    assert f[FieldId.ISSUING_COUNTRY].text == "UKR"
    assert f[FieldId.SEX].text == "F"
    assert f[FieldId.ISSUE_DATE].text == "13.03.2026"
    assert all(v.confidence is Confidence.LOW for v in f.values())  # never a confident ✅


def test_cropped_page_ocr_variants_from_real_photo():
    """OCR output measured on a real cropped photo: Latin half of the name starts with a
    Cyrillic Д, nationality in Latin look-alikes, «Ч/M» read as «4/M»."""
    lines = cropped_lines(surname="ДОРОШЕНКО/ДОRОSНЕNКО", sex="4/M", nationality="YKPAЇHA/UKRAINE")
    f = _no_mrz(lines).fields
    assert f[FieldId.SURNAME].text == "DOROSHENKO"
    assert f[FieldId.SEX].text == "M"
    assert f[FieldId.NATIONALITY].text == "UKR"


def test_cropped_page_issuing_country_when_code_unreadable():
    # A Ukrainian data page is issued by Ukraine; the printed code is only a second sighting.
    f = _no_mrz(cropped_lines(code="")).fields
    assert f[FieldId.ISSUING_COUNTRY].text == "UKR"


def test_mrz_values_are_not_replaced_by_printed_ones():
    page = read_data_page(cropped_lines(), "IVANENKO", "OLENA", date(2036, 3, 13), today=TODAY)
    for fid in (FieldId.BIRTH_DATE, FieldId.EXPIRY_DATE, FieldId.NATIONALITY,
                FieldId.ISSUING_COUNTRY):  # fmt: skip
        assert fid not in page.fields  # MRZ (check-digit protected) stays the source


def test_number_label_cut_by_crop_with_latin_lookalikes_in_ukrainian_half():
    # Real OCR output on a photo cropped at the right edge: "No." cut off, and the Ukrainian
    # half read with Latin H/o/p. Neither half matched, so the number was never read.
    lines = ua_lines()
    lines[2] = _l("Hoмер pаспорта/Passрort", 905, 100)
    page = read_data_page(lines, today=TODAY)
    assert page.doc_number == "AB123456"


# ------------------------------------------------------------------ blurry page (labels lost)
# Out-of-focus photos: the small italic labels turn to mush while the big values stay readable
# (OCR output modelled on blurred specimen crops). Label lookup first; values found by their
# shape only for the fields it misses — always LOW, and only when exactly one reading fits.

_MUSH = {"Прізвище/ Surname": "Пpо", "Ім'я/ Given Names": "Im^'/", "Стать/ Sex": "Ser",
         "Громадянство/ Nationality": "TBO", "Дата народження/ Date of birth": "Aara",
         "Дата видачі/ Date of issue": "Data", "Номер паспорта/ Passport No.": "Hoмe",
         "Дата закінчення строку дії/ Date of expiry": "LaTa", "Орган, що видав/ Authority": "Da",
         "Місце народження/ Place of birth": "Pacecfbirt", "Код держави/ Country code": "Кодд",
         "Запис №/ Record No.": "AIH", "Тип/ Type": "Тиn",
         "Підпис пред'явника/ Holder's signature": "Пидли"}  # fmt: skip


def blurry_lines(**kw):
    return [_l(_MUSH.get(ln.text, ln.text), ln.x0, ln.y0) for ln in cropped_lines(**kw)]


def test_blurry_page_values_found_by_their_shape():
    rec = _no_mrz(blurry_lines())
    f = rec.fields
    assert rec.ukrainian_data_page
    expected = {
        FieldId.SURNAME: "IVANENKO", FieldId.GIVEN_NAMES: "OLENA",
        FieldId.NATIVE_NAME: "ІВАНЕНКО ОЛЕНА", FieldId.SEX: "F",
        FieldId.BIRTH_DATE: "17.05.1988", FieldId.ISSUE_DATE: "13.03.2026",
        FieldId.EXPIRY_DATE: "13.03.2036", FieldId.DOC_NUMBER: "AB123456",
        FieldId.AUTHORITY: "8012", FieldId.PLACE_OF_BIRTH: "ЗАПОРІЗЬКА ОБЛ/UKR",
        FieldId.NATIONALITY: "UKR", FieldId.ISSUING_COUNTRY: "UKR",
    }  # fmt: skip
    assert {fid: f[fid].text for fid in expected if fid in f} == expected
    assert all(v.confidence is Confidence.LOW for v in f.values())


def test_blurry_page_label_reading_still_comes_first():
    # The issue-date label survived: its value is taken from the label, the rest by shape.
    lines = blurry_lines()
    lines = [_l("Дата видачі/ Date of issue", ln.x0, ln.y0) if ln.text == "Data" else ln
             for ln in lines]  # fmt: skip
    f = _no_mrz(lines).fields
    assert f[FieldId.ISSUE_DATE].text == "13.03.2026"
    assert f[FieldId.BIRTH_DATE].text == "17.05.1988"
    assert f[FieldId.EXPIRY_DATE].text == "13.03.2036"


def test_blurry_page_ambiguous_names_are_not_guessed():
    lines = blurry_lines() + [_l("ПЕТРЕНКО/PETRENKO", 425, 300)]  # a third name-like line
    f = _no_mrz(lines).fields
    assert FieldId.SURNAME not in f and FieldId.GIVEN_NAMES not in f


def test_blurry_page_type_label_is_not_a_third_name_pair():
    # Measured OCR on a real page: the label «Тип/ Type» (Typ ~ Type by transliteration).
    # Labels are mixed case; names are printed in capitals.
    f = _no_mrz(blurry_lines() + [_l("Тип/ Туре", 20, 40)]).fields
    assert f[FieldId.SURNAME].text == "IVANENKO"
    assert f[FieldId.GIVEN_NAMES].text == "OLENA"


@pytest.mark.parametrize("tail", ["/УКР", "/УКR"])
def test_blurry_page_place_with_cyrillic_country_code(tail):
    # Measured OCR on a real page: the place's "/UKR" read as "/УКР" or "/УКR" (У for U).
    lines = [_l("ЗАПОРІЗЬКА ОБЛ." + tail, ln.x0, ln.y0) if ln.text.endswith("/UKR") else ln
             for ln in blurry_lines()]  # fmt: skip
    # Same value the label would give for this text (the Cyrillic code is dropped).
    assert _no_mrz(lines).fields[FieldId.PLACE_OF_BIRTH].text == "ЗАПОРІЗЬКА ОБЛ"


def test_blurry_page_dates_in_wrong_order_are_not_assigned():
    # Issue and expiry swapped on the page: the 10-year validity rule fails -> no date guessed.
    swap = {"13 БЕР/MAR 26": "13 БЕР/MAR 36", "13 БЕР/MAR 36": "13 БЕР/MAR 26"}
    lines = [_l(swap.get(ln.text, ln.text), ln.x0, ln.y0) for ln in blurry_lines()]
    f = _no_mrz(lines).fields
    for fid in (FieldId.BIRTH_DATE, FieldId.ISSUE_DATE, FieldId.EXPIRY_DATE):
        assert fid not in f


def test_blurry_page_two_dates_only_if_ten_years_apart():
    lines = [ln for ln in blurry_lines() if ln.text != "17 ТРА/MAY 88"]
    f = _no_mrz(lines).fields
    assert (f[FieldId.ISSUE_DATE].text, f[FieldId.EXPIRY_DATE].text) == ("13.03.2026", "13.03.2036")
    assert FieldId.BIRTH_DATE not in f
    lines = [ln for ln in lines if ln.text != "13 БЕР/MAR 36"] + [_l("13 БЕР/MAR 35", 425, 630)]
    f = _no_mrz(lines).fields
    assert FieldId.ISSUE_DATE not in f and FieldId.EXPIRY_DATE not in f


def test_single_ukrainian_looking_line_is_not_a_data_page():
    # One date-like line on some other document must not trigger the Ukrainian reader.
    rec = _no_mrz([_l("RANDOM HEADER", 100, 50), _l("13 БЕР/MAR 26", 100, 100)])
    assert not rec.readable and not rec.ukrainian_data_page


def test_foreign_page_without_labels_is_not_read_as_ukrainian():
    lines = [_l("KOWALSKA", 400, 200), _l("ANNA", 400, 260), _l("12.03.1990", 400, 320),
             _l("POLSKA", 400, 380), _l("AB1234567", 900, 140)]  # fmt: skip
    rec = _no_mrz(lines)
    assert not rec.readable and not rec.ukrainian_data_page


def test_label_ending_in_three_letters_is_not_a_place():
    # Real OCR output on a blank passport cover: the label «Стать/Sex» read as "Статы/Seх".
    from passcheck.passport_ua import _place_by_content

    assert _place_by_content([_l("Статы/Seх", 400, 100)]) is None
    assert _place_by_content([_l("М. КИЇВ/UKR", 400, 100)]) is not None


def _split_date(lines, text, parts_x):
    """Replace a date line by its OCR fragments on the same row (measured on blurred photos:
    "19 ЛИС/NOV 31" read as "19" + "ЛИС/NOV" + "31")."""
    out = [ln for ln in lines if ln.text != text]
    y = next(ln.y0 for ln in lines if ln.text == text)
    return out + [_l(part, x, y) for part, x in zip(text.split(), parts_x, strict=True)]


def test_blurry_date_split_into_fragments_is_joined():
    lines = _split_date(blurry_lines(), "13 БЕР/MAR 36", (425, 470, 590))
    lines = _split_date(lines, "17 ТРА/MAY 88", (425, 470, 590))
    f = _no_mrz(lines).fields
    assert f[FieldId.EXPIRY_DATE].text == "13.03.2036"
    assert f[FieldId.BIRTH_DATE].text == "17.05.1988"


def test_labelled_date_split_into_fragments_is_joined():
    lines = _split_date(cropped_lines(), "13 БЕР/MAR 36", (425, 470, 590))
    f = _no_mrz(lines).fields
    assert f[FieldId.EXPIRY_DATE].text == "13.03.2036"


def test_fragments_of_different_columns_are_not_joined():
    # "26" printed far right (another column) must not complete the date on the left.
    lines = [ln for ln in blurry_lines() if ln.text not in ("13 БЕР/MAR 26", "8012")]
    lines += [_l("13 БЕР/MAR", 425, 560), _l("26", 905, 560)]
    f = _no_mrz(lines).fields
    assert FieldId.ISSUE_DATE not in f


def test_garbage_under_authority_label_falls_back_to_the_only_four_digit_code():
    # Blurred real photo: the label's nearest line was a piece of the signature label.
    lines = [ln for ln in cropped_lines() if ln.text != "8012"]
    lines += [_l("'явника/ Holdе", 905, 562), _l("8012", 1100, 560)]
    f = _no_mrz(lines).fields
    assert f[FieldId.AUTHORITY].text == "8012"


def test_overlapping_fragment_boxes_are_joined():
    # Blurred real photo: detector boxes of neighbouring fragments overlap a little.
    lines = [ln for ln in blurry_lines() if ln.text != "13 БЕР/MAR 36"]
    lines += [OcrLine("13", (425, 630, 470, 656), 0.9),
              OcrLine("БЕР/MAR", (455, 630, 560, 656), 0.9),
              OcrLine("36", (545, 630, 585, 656), 0.9)]  # fmt: skip
    assert _no_mrz(lines).fields[FieldId.EXPIRY_DATE].text == "13.03.2036"


def test_engine_reads_specimen_issue_label(engine, fixture_image):
    # Exact characters differ slightly across CPUs (Windows vs macOS float kernels can turn a
    # borderline "e" into Cyrillic "е"), so check the label the way the app finds it.
    from passcheck.passport_ua import find_anchor

    assert find_anchor(engine.read(fixture_image("ua_passport_specimen.jpg")), "issue") is not None
