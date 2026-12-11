from datetime import date

import pytest

from zvirka_core.normalize import (
    fold_to_cyrillic,
    norm_authority,
    norm_cyrillic_name,
    norm_doc_number,
    norm_latin_name,
    norm_sex,
    parse_ds160_date,
    parse_mrz_date,
    parse_passport_date,
    resolve_two_digit_year,
    split_ds160_name,
    to_mrz_name,
    transliterate_ua,
)

TODAY = date(2026, 11, 30)


# ----------------------------------------------------------------- dates (covers AE1)


def test_same_birth_date_in_three_formats_normalizes_identically():
    expected = date(1988, 5, 17)
    assert parse_ds160_date("17 MAY 1988") == expected
    assert parse_passport_date("17 ТРА/MAY 88", "birth", TODAY) == expected
    assert parse_mrz_date("880517", "birth", TODAY) == expected


@pytest.mark.parametrize(
    "text",
    ["25 ВЕР/SEP 13", "25 BEP/SEP13", "25 SEP 13", "25 ВЕР 13", "25 SEP 2013", "25 BEP/SEP 2013"],
)
def test_passport_date_variants(text):
    assert parse_passport_date(text, "issue", TODAY) == date(2013, 9, 25)


def test_passport_date_uses_ukrainian_month_when_latin_half_garbled():
    assert parse_passport_date("24 СЕР/A#G 91", "birth", TODAY) == date(1991, 8, 24)


def test_issue_date_resolves_with_known_expiry():
    assert parse_passport_date("13 БЕР/MAR 26", "issue", TODAY, expiry=date(2036, 3, 13)) == date(
        2026, 3, 13
    )


def test_two_digit_year_rules():
    assert resolve_two_digit_year(91, "birth", TODAY) == 1991
    assert resolve_two_digit_year(5, "birth", TODAY) == 2005
    assert resolve_two_digit_year(27, "birth", TODAY) == 1927  # future birth year impossible
    assert resolve_two_digit_year(12, "expiry", TODAY) == 2012
    assert resolve_two_digit_year(36, "expiry", TODAY) == 2036


@pytest.mark.parametrize("bad", ["31 FEBRUARY 1990", "", "DECEMBER 1991", "29 FOO 1991", "garbage"])
def test_unparseable_ds160_dates_return_none(bad):
    assert parse_ds160_date(bad) is None


@pytest.mark.parametrize("bad", ["", "1234", "991332", "ABCDEF"])
def test_unparseable_mrz_dates_return_none(bad):
    assert parse_mrz_date(bad, "birth", TODAY) is None


# ----------------------------------------------------------------- names


def test_cyrillic_with_latin_homoglyphs_folds_to_pure_cyrillic():
    ocr = "TKAЧЕНКО"  # T, K, A are Latin
    assert norm_cyrillic_name(ocr) == norm_cyrillic_name("ТКАЧЕНКО")


def test_cyrillic_impossible_glyphs_fold():
    assert fold_to_cyrillic("TKA4ЁHKO") == "ТКАЧЕНКО"


def test_apostrophe_variants_normalize_identically():
    forms = ["МАР'ЯНА", "МАР’ЯНА", "МАРʼЯНА"]
    assert len({norm_cyrillic_name(f) for f in forms}) == 1


def test_whitespace_and_trailing_punctuation_removed():
    assert norm_latin_name("  SYDORENKO ,  ") == "SYDORENKO"
    assert norm_cyrillic_name("СИДОРЕНКО   ТЕТЯНА") == "СИДОРЕНКО ТЕТЯНА"


def test_hyphenated_surname_to_mrz_form():
    assert to_mrz_name("KOVAL-SHEVCHENKO") == "KOVAL<SHEVCHENKO"
    assert to_mrz_name("ANNA MARIA") == "ANNA<MARIA"


def test_split_ds160_name():
    assert split_ds160_name("SYDORENKO, TETIANA") == ("SYDORENKO", "TETIANA")
    assert split_ds160_name("IVANENKO, OLENA MARIIA") == ("IVANENKO", "OLENA MARIIA")


@pytest.mark.parametrize(
    "cyr,lat",
    [
        ("МАР'ЯНА", "MARIANA"),
        ("ТКАЧЕНКО", "TKACHENKO"),
        ("СИДОРЕНКО ТЕТЯНА", "SYDORENKO TETIANA"),
        ("ЮЛІЯ", "YULIIA"),
        ("ЄВГЕН", "YEVHEN"),
        ("ЗГУРСЬКИЙ", "ZGHURSKYI"),
        ("ЇЖАКЕВИЧ", "YIZHAKEVYCH"),
        ("ЩЕРБАК", "SHCHERBAK"),
        ("ОЛЕКСІЙ", "OLEKSII"),
    ],
)
def test_official_ukrainian_transliteration(cyr, lat):
    assert transliterate_ua(cyr) == lat


def test_misread_cyrillic_does_not_transliterate_to_mrz_name():
    # Real spike failure: МАР'ЯНА read as MAP'AHA -> must not look consistent with MARIANA.
    assert transliterate_ua("MAP'AHA") != "MARIANA"


# ----------------------------------------------------------------- other fields


@pytest.mark.parametrize(
    "raw,expected",
    [("FEMALE", "F"), ("F", "F"), ("Ж/F", "F"), ("MALE", "M"), ("Ч/M", "M"), ("x", "X")],
)
def test_sex(raw, expected):
    assert norm_sex(raw) == expected


def test_unknown_sex_is_none():
    assert norm_sex("UNKNOWN") is None


def test_doc_number_strips_noise_and_homoglyphs():
    assert norm_doc_number("FX 123456") == "FX123456"
    assert norm_doc_number("ХХ000000") == "XX000000"  # Cyrillic Х


def test_authority_requires_four_digits():
    assert norm_authority("2124") == "2124"
    assert norm_authority("21 24") == "2124"
    assert norm_authority("XXXX") is None
    assert norm_authority("212") is None


# ----------------------------------------------------------------- found by synthetic eval


def test_ocr_noise_inside_month_does_not_shift_day():
    # "СІЧ" read as "CI4": the stray digit must not become the day.
    assert parse_passport_date("22 CI4/JAN 23", "issue", TODAY) == date(2023, 1, 22)


def test_letter_o_in_year_repaired():
    assert parse_passport_date("19 ЖОВ/ОСТ О0", "birth", TODAY) == date(2000, 10, 19)


@pytest.mark.parametrize(
    "ocr,latin,expected",
    [
        ("СВГЕНІЯ", "YEVHENIIA", "ЄВГЕНІЯ"),
        ("ІРІЙ", "YURII", "ЮРІЙ"),
        ("ПИДДУБНИЙ", "PIDDUBNYI", "ПІДДУБНИЙ"),
        ("МАР'АНЕНКО", "MARIANENKO", "МАР'ЯНЕНКО"),
        ("ФОHЧАРУK", "HONCHARUK", "ГОНЧАРУК"),
        ("МЙКОЛА", "MYKOLA", "МИКОЛА"),
        ("3FYPCЬКИЙ", "ZGHURSKYI", "ЗГУРСЬКИЙ"),
        ("ШЕРБАК", "SHCHERBAK", "ЩЕРБАК"),
        ("КОВАЛЬ-ШЕВЧУК", "KOVAL SHEVCHUK", "КОВАЛЬ-ШЕВЧУК"),
        ("ОПЕНА", "OLENA", None),  # Л->П is not a known safe confusion: no guess
    ],
)
def test_cyrillic_correction_guided_by_latin(ocr, latin, expected):
    from zvirka_core.normalize import correct_cyrillic_by_latin

    assert correct_cyrillic_by_latin(ocr, latin) == expected
