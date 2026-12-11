"""The «Стать / Sex» field: MRZ letter, printed «Ж/F», DS-160 wording."""

from datetime import date

import pytest

from passcheck.models import Confidence, FieldId, FieldValue, Source
from passcheck.mrz import parse_candidate, to_fields
from passcheck.passport import merge_sex
from passcheck.passport_ua import printed_sex
from zvirka_core.normalize import norm_sex

TODAY = date(2026, 11, 30)
# Public-domain Ukrainian specimen MRZ, with the sex letter (position 20 of line 2) varied.
UA_L1 = "P<UKRTKACHENKO<<MARIANA<<<<<<<<<<<<<<<<<<<<<"
UA_L2 = "XX000000<0UKR9108242{}23092571234567890<<<<70"


@pytest.mark.parametrize(
    ("letter", "sex", "conf"),
    [
        ("F", "F", Confidence.HIGH),
        ("M", "M", Confidence.HIGH),
        ("E", "F", Confidence.LOW),  # blurry photo: F lost its bottom stroke
        ("P", "F", Confidence.LOW),
        ("H", "M", Confidence.LOW),
        ("N", "M", Confidence.LOW),
        ("Z", "?", Confidence.LOW),  # nothing it could plausibly be
    ],
)
def test_mrz_sex_letter_and_lookalikes(letter, sex, conf):
    res = parse_candidate([UA_L1, UA_L2.format(letter)], TODAY)
    assert res.core_valid == 3  # the sex letter isn't covered by any check digit
    fv = to_fields(res, names_confirmed=True, number_confirmed=True)[FieldId.SEX]
    assert (fv.text, fv.confidence) == (sex, conf)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Ж/F", ("F", True)),
        ("Ч/M", ("M", True)),
        ("K/F", ("F", True)),  # Ж read as K (measured on the specimen photo)
        ("Ж / E", ("F", True)),
        ("Ж/", ("F", False)),  # one half only: likely, not certain
        ("/M", ("M", False)),
        ("Ж/M", (None, False)),  # halves disagree
        ("", (None, False)),
    ],
)
def test_printed_sex(text, expected):
    assert printed_sex(text) == expected


H, L = Confidence.HIGH, Confidence.LOW


@pytest.mark.parametrize(
    ("mrz", "printed", "expected"),
    [
        (("F", H), ("F", H), ("F", H)),
        (("F", L), ("F", H), ("F", H)),  # guessed MRZ letter confirmed by the page
        (("F", L), ("F", L), ("F", L)),
        (("?", L), ("F", H), ("F", H)),  # MRZ letter unreadable: the page decides
        (("?", L), ("M", L), ("M", L)),
        (("F", H), ("M", H), ("F", L)),  # clear MRZ letter vs page: keep, but check
        (("F", L), ("M", H), ("?", L)),  # guess contradicted: no reading
        (("X", H), ("F", H), ("X", H)),  # "<" in the MRZ is the official value
    ],
)
def test_merge_sex(mrz, printed, expected):
    out = merge_sex(
        FieldValue(mrz[0], mrz[1], Source.MRZ), FieldValue(printed[0], printed[1], Source.DATA_PAGE)
    )
    assert (out.text, out.confidence) == expected


@pytest.mark.parametrize(
    ("text", "sex"),
    [
        ("FEMALE", "F"), ("Female", "F"), ("F", "F"), ("Ж/F", "F"), ("Ж", "F"),
        ("жіноча", "F"), ("Жін.", "F"), ("ЖIНОЧА", "F"),  # Latin I inside
        ("MALE", "M"), ("M", "M"), ("Ч/M", "M"), ("чоловіча", "M"), ("Чол.", "M"),
        ("", None), ("UNKNOWN", None),
    ],
)  # fmt: skip
def test_norm_sex_accepts_english_and_ukrainian_forms(text, sex):
    assert norm_sex(text) == sex


@pytest.mark.parametrize("text", ["4/M", "Ч/М", "4/М"])  # Ч read as a digit; Cyrillic М
def test_printed_male_ocr_variants(text):
    assert printed_sex(text) == ("M", True)


# Measured on the official (female) specimen: Ж/F at lower resolutions and blur.
@pytest.mark.parametrize("text", ["Ж/F", "ж/f", "K/F", "X/F", "Ж/Е", "Ж/Ё", "Ж/E"])
def test_printed_female_ocr_variants(text):
    assert printed_sex(text) == ("F", True)
