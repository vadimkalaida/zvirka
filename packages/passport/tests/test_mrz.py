from datetime import date

import cv2
import numpy as np
import pytest

from passcheck.models import Confidence, FieldId
from passcheck.mrz import (
    check_digit,
    clean_mrz_text,
    find_mrz_lines,
    is_mrz_candidate,
    parse_candidate,
    read_mrz,
    to_fields,
)
from zvirka_core.ocr.engine import OcrLine

TODAY = date(2026, 11, 30)

# Public ICAO 9303 specimens (fictional "Utopia" holder).
TD3 = [
    "P<UTOERIKSSON<<ANNA<MARIA<<<<<<<<<<<<<<<<<<<",
    "L898902C36UTO7408122F1204159ZE184226B<<<<<10",
]
TD1 = [
    "I<UTOD231458907<<<<<<<<<<<<<<<",
    "7408122F1204159UTO<<<<<<<<<<<6",
    "ERIKSSON<<ANNA<MARIA<<<<<<<<<<",
]
TD2 = ["I<UTOERIKSSON<<ANNA<MARIA<<<<<<<<<<<", "D231458907UTO7408122F1204159<<<<<<<6"]
# Public-domain Ukrainian passport specimen (tests/fixtures/ua_passport_specimen.jpg).
UA = [
    "P<UKRTKACHENKO<<MARIANA<<<<<<<<<<<<<<<<<<<<<",
    "XX000000<0UKR9108242F23092571234567890<<<<70",
]


def test_check_digit_examples():
    assert check_digit("L898902C3") == 6
    assert check_digit("740812") == 2
    assert check_digit("120415") == 9


def test_td3_specimen_parses_with_all_checks_valid():
    r = parse_candidate(TD3, TODAY)
    assert r.doc_format == "TD3"
    assert (r.surname, r.given_names) == ("ERIKSSON", "ANNA MARIA")
    assert r.doc_number == "L898902C3"
    assert r.nationality == "UTO" and r.issuing_state == "UTO"
    assert r.birth_date == date(1974, 8, 12)
    assert r.sex == "F"
    assert r.expiry_date == date(2012, 4, 15)
    assert r.all_valid


def test_td1_specimen_parses():  # covers AE4 (MRZ part)
    r = parse_candidate(TD1, TODAY)
    assert r.doc_format == "TD1"
    assert r.doc_number == "D23145890"
    assert (r.surname, r.given_names) == ("ERIKSSON", "ANNA MARIA")
    assert r.birth_date == date(1974, 8, 12)
    assert r.all_valid


def test_td2_specimen_parses():
    r = parse_candidate(TD2, TODAY)
    assert r.doc_format == "TD2"
    assert r.doc_number == "D23145890"
    assert r.all_valid


def test_ukrainian_specimen_parses():
    r = parse_candidate(UA, TODAY)
    assert (r.surname, r.given_names, r.doc_number) == ("TKACHENKO", "MARIANA", "XX000000")
    assert r.birth_date == date(1991, 8, 24) and r.expiry_date == date(2023, 9, 25)
    assert r.all_valid


def test_letter_o_in_birth_date_is_repaired():
    bad = [TD3[0], TD3[1].replace("7408122", "74O8122")]
    r = parse_candidate(bad, TODAY)
    assert r.birth_date == date(1974, 8, 12)
    assert r.checks["birth_date"]


def test_ukrainian_doc_number_repaired_by_known_layout():
    bad = [UA[0], "XXOOOOOO<" + UA[1][9:]]  # letters O where the layout requires digits
    r = parse_candidate(bad, TODAY)
    assert r.doc_number == "XX000000"
    assert r.checks["doc_number"]


def test_unknown_layout_doc_number_is_not_guessed():
    bad = [TD3[0], "L8989O2C3" + TD3[1][9:]]  # O instead of 0, layout unknown for UTO
    r = parse_candidate(bad, TODAY)
    assert r.doc_number == "L8989O2C3"
    assert not r.checks["doc_number"]


def test_substituted_doc_number_digit_fails_and_is_never_high_confidence():  # covers AE3
    bad = [TD3[0], "L898903C3" + TD3[1][9:]]  # 2 -> 3
    r = parse_candidate(bad, TODAY)
    assert not r.checks["doc_number"]
    fields = to_fields(r, names_confirmed=True, number_confirmed=True)
    assert fields[FieldId.DOC_NUMBER].confidence is Confidence.FAILED


def test_valid_number_without_second_sighting_is_only_low_confidence():
    fields = to_fields(parse_candidate(UA, TODAY), names_confirmed=True, number_confirmed=False)
    assert fields[FieldId.DOC_NUMBER].confidence is Confidence.LOW


def test_repair_adds_no_false_acceptance_beyond_icao_blind_spots():
    """Wrong single-char substitutions may pass only when the ICAO check digit itself is blind."""
    for base in (TD3, UA):
        number, cd = base[1][:9], int(base[1][9])
        for i, ch in enumerate(number):
            if ch == "<":
                continue
            for rep in "0123456789ACEFHJKMNPRTUVWXY":
                if rep == ch:
                    continue
                r = parse_candidate([base[0], base[1][:i] + rep + base[1][i + 1 :]], TODAY)
                if r.checks["doc_number"]:
                    # Only acceptable if this exact (possibly repaired) number fools the digit.
                    assert check_digit(r.doc_number.ljust(9, "<")) == cd


def test_missing_and_extra_fillers_are_tolerated():
    short = [TD3[0][:-5], TD3[1]]  # OCR dropped trailing fillers
    assert parse_candidate(short, TODAY).all_valid
    inner = [UA[0], UA[1].replace("<<<<70", "<<<70")]  # dropped one inner filler
    assert parse_candidate(inner, TODAY).all_valid


def test_truncated_name_flagged():
    long_name = "P<UTOVERYLONGSURNAMEXXXXXXXXXXXX<<FIRSTNAMES"
    assert len(long_name) == 44
    r = parse_candidate([long_name, TD3[1]], TODAY)
    assert r.name_truncated


def test_clean_mrz_text_handles_lookalikes():
    assert clean_mrz_text("P«UKR TKACHENKO‹‹MARIANA") == "P<<UKRTKACHENKO<<MARIANA"
    assert clean_mrz_text("ХХ000000<0UKR") == "XX000000<0UKR"  # Cyrillic Х


def test_is_mrz_candidate():
    assert is_mrz_candidate(UA[0])
    assert not is_mrz_candidate("Дата видачi/ Date of issue")
    assert not is_mrz_candidate("short<<")


def test_find_mrz_lines_merges_split_row_and_ignores_text():
    lines = [
        OcrLine("Surname", (0, 0, 100, 20), 0.9),
        OcrLine("P<UKRTKACHENKO<<MARIANA<<<<<", (0, 200, 300, 230), 0.9),
        OcrLine("<<<<<<<<<<<<<<<", (305, 202, 450, 231), 0.9),
        OcrLine(UA[1], (0, 260, 450, 290), 0.9),
    ]
    cand = find_mrz_lines(lines)
    assert cand.lines[0].startswith("P<UKRTKACHENKO<<MARIANA<<<<<<<<<")
    assert cand.lines[1] == UA[1]


def test_no_mrz_in_plain_text():
    assert find_mrz_lines([OcrLine("Name Provided:", (0, 0, 100, 20), 0.9)]) is None


def test_to_fields_confidences():
    fields = to_fields(parse_candidate(UA, TODAY), names_confirmed=False, number_confirmed=True)
    assert fields[FieldId.DOC_NUMBER].confidence is Confidence.HIGH
    assert fields[FieldId.SURNAME].confidence is Confidence.LOW
    assert fields[FieldId.NATIONALITY].text == "UKR"
    assert fields[FieldId.SEX].text == "F"


# ------------------------------------------------------------------ image integration


def test_read_mrz_from_specimen_image(engine, fixture_image):
    img = fixture_image("ua_passport_specimen.jpg")
    reading = read_mrz(engine, img, engine.read(img), TODAY)
    assert reading is not None
    assert reading.result.all_valid
    assert reading.result.doc_number == "XX000000"


@pytest.mark.parametrize("variant", ["blur", "jpeg", "tilt"])
def test_read_mrz_from_degraded_specimen(engine, fixture_image, variant):
    img = fixture_image("ua_passport_specimen.jpg")
    h, w = img.shape[:2]
    if variant == "blur":
        img = cv2.GaussianBlur(img, (5, 5), 1.6)
    elif variant == "jpeg":
        img = cv2.imdecode(cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 35])[1], 1)
    else:
        m = cv2.getRotationMatrix2D((w / 2, h / 2), 4, 1.0)
        img = cv2.warpAffine(img, m, (w, h), borderValue=(255, 255, 255))
    reading = read_mrz(engine, img, engine.read(img), TODAY)
    assert reading is not None and reading.result.all_valid


def test_read_mrz_none_on_blank(engine):
    blank = np.full((600, 900, 3), 255, np.uint8)
    assert read_mrz(engine, blank, [], TODAY) is None


def test_passport_with_dropped_trailing_fillers_is_not_mistaken_for_td2():
    # Real eval case: line 1 lost most '<' fillers (36 chars) on a tilted photo.
    l1 = "P<UKRMARIANENKO<<NATALIIA<<<<<<<<<<<"
    l2 = "XX000000<0UKR9108242F23092571234567890<<<<70"
    r = parse_candidate([l1, l2], TODAY)
    assert r.doc_format == "TD3" and r.all_valid
    assert (r.surname, r.given_names) == ("MARIANENKO", "NATALIIA")


def test_date_row_plus_mrz_line1_is_not_an_mrz():
    """Regression (user report): MRZ line 2 not detected on the full page; a data-page row
    ("24 СЕР/AUG 91" + record number) was paired with MRZ line 1 and parsed as garbage."""
    lines = [
        OcrLine("24 CEP/AUG 91", (424, 419, 683, 462), 0.95),
        OcrLine("1234567890", (912, 416, 1119, 459), 0.99),
        OcrLine("P<UKRKALASHNYK<<OLENA<<<<<<<<<<<<<<<<<<<<<<<", (67, 803, 1341, 845), 0.9),
    ]
    assert find_mrz_lines(lines) is None


def test_garbage_pair_is_not_plausible():
    r = parse_candidate(["24CEPAUG911234567890<<<<<<<<<<<<", UA[0]], TODAY)
    assert r is None or not r.plausible


def test_empty_fields_do_not_count_as_valid_core_checks():
    r = parse_candidate(["P<UTO<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<", "<" * 44], TODAY)
    assert r is None or r.core_valid == 0
