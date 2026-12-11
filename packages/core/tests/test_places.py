import pytest

from zvirka_core.places import (
    PlaceOutcome,
    compare_places,
    lookup_cyrillic,
    lookup_latin,
    parse_ds160_place,
    parse_passport_place,
    region_from_latin,
)

Out = PlaceOutcome


@pytest.mark.parametrize(
    "passport,ds160,expected",
    [
        # same city, father's usual DS-160 format
        ("М. ЗАПОРІЖЖЯ/UKR", "ZAPORIZHZHIA, ZAPORIZHZHIA REG, UKRAINE", Out.MATCH),
        ("М.ЧЕРКАСИ/UKR", "CHERKASY, CHERKASY REG, UKRAINE", Out.MATCH),
        ("М. КИЇВ/UKR", "KYIV, KYIV REG, UKRAINE", Out.MATCH),
        ("М. КИЇВ/UKR", "KYIV, UKRAINE", Out.MATCH),
        ("М. ДРОГОБИЧ/UKR", "DROHOBYCH, LVIV REG, UKRAINE", Out.MATCH),
        (
            "М. КАМ'ЯНСЬКЕ/UKR",
            "KAMIANSKE, KAMIANSKE RAION, DNIPROPETROVSK OBLAST, UKRAINE",
            Out.MATCH,
        ),
        # renamed city: old name in passport, current name in DS-160 (and vice versa)
        ("М. ДНІПРОПЕТРОВСЬК/UKR", "DNIPRO, DNIPROPETROVSK REG, UKRAINE", Out.MATCH),
        ("М. ДНІПРОПЕТРОВСЬК/UKR", "DNIPROPETROVSK, UKRAINE", Out.MATCH),
        ("М. КІРОВОГРАД/UKR", "KROPYVNYTSKYI, KIROVOHRAD REG, UKRAINE", Out.MATCH),
        # non-official Latin spelling in the DS-160
        ("М. ЧЕРКАСИ/UKR", "CHERKASSY, UKRAINE", Out.MATCH),
        ("М. ОДЕСА/UKR", "ODESSA, ODESA REG, UKRAINE", Out.MATCH),
        # OCR noise: Latin homoglyphs, and one wrong letter snapped to a known city
        ("M. ЧЕРКАCИ/UKR", "CHERKASY, CHERKASY REG, UKRAINE", Out.MATCH),
        ("М. ЧЕРКАСN/UKR", "CHERKASY, CHERKASY REG, UKRAINE", Out.MATCH),
        # different real cities
        ("М.ЧЕРКАСИ/UKR", "ZAPORIZHZHIA, ZAPORIZHZHIA REG, UKRAINE", Out.MISMATCH),
        ("М. ЛЬВІВ/UKR", "KYIV, KYIV REG, UKRAINE", Out.MISMATCH),
        # region-only passports
        ("ЗАПОРІЗЬКА ОБЛ./UKR", "ZAPORIZHZHIA, ZAPORIZHZHIA REG, UKRAINE", Out.REGION_MATCH),
        ("ЧЕРКАСЬКА ОБЛ./UKR", "CHERKASY, UKRAINE", Out.REGION_MATCH),
        (
            "ДНІПРОПЕТРОВСЬКА ОБЛ./UKR",
            "KAMIANSKE, DNIPROPETROVSK OBLAST, UKRAINE",
            Out.REGION_MATCH,
        ),  # fmt: skip
        ("КИЇВСЬКА ОБЛ./UKR", "KYIV, UKRAINE", Out.REGION_MATCH),
        ("ЛЬВІВСЬКА ОБЛ./UKR", "ZAPORIZHZHIA, ZAPORIZHZHIA REG, UKRAINE", Out.MISMATCH),
        # DS-160 internally inconsistent: Drohobych is in Lviv oblast
        ("М. ДРОГОБИЧ/UKR", "DROHOBYCH, ZAPORIZHZHIA REG, UKRAINE", Out.DS160_REGION_INCONSISTENT),
        # undecidable -> check by eye, never a guess
        ("С. НЕІСНУЮЧЕСЕЛО/UKR", "SOMEWHERE, LVIV REG, UKRAINE", Out.UNKNOWN),
        ("М. ЧЕРКАСN/UKR", "ZAPORIZHZHIA, ZAPORIZHZHIA REG, UKRAINE", Out.UNKNOWN),  # snapped
        ("", "KYIV, UKRAINE", Out.UNKNOWN),
        # born abroad
        ("М. ВАРШАВА/POL", "WARSAW, POLAND", Out.UNKNOWN),
        ("М. ВАРШАВА/POL", "KYIV, UKRAINE", Out.MISMATCH),
    ],
)
def test_compare_places(passport, ds160, expected):
    assert compare_places(passport, ds160) is expected


def test_parse_passport_place_forms():
    p = parse_passport_place("М.ЧЕРКАСИ/UKR")
    assert (p.settlement, p.category_hint, p.country) == ("ЧЕРКАСИ", "М", "UKR")
    p = parse_passport_place("ЗАПОРІЗЬКА ОБЛ./UKR")
    assert (p.settlement, p.region) == (None, "ZAPORIZHZHIA")
    p = parse_passport_place("СМТ ПЕЧЕНІГИ")
    assert (p.settlement, p.category_hint, p.country) == ("ПЕЧЕНІГИ", "Т", None)


def test_parse_ds160_place():
    d = parse_ds160_place("ZAPORIZHZHIA, ZAPORIZHZHIA REG, UKRAINE")
    assert (d.city, d.region, d.country) == ("ZAPORIZHZHIA", "ZAPORIZHZHIA", "UKRAINE")
    d = parse_ds160_place("KAMIANSKE, Kamianske Raion, Dnipropetrovsk Oblast, Ukraine")
    assert (d.city, d.region) == ("KAMIANSKE", "DNIPROPETROVSK")


@pytest.mark.parametrize(
    "text,key",
    [("ZAPORIZHZHIA REG", "ZAPORIZHZHIA"), ("LVIV OBLAST", "LVIV"), ("Ivano-Frankivsk region",
     "IVANO_FRANKIVSK"), ("DNIPROPETROVSKA OBL.", "DNIPROPETROVSK"), ("ATLANTIS REG", None)],
)  # fmt: skip
def test_region_from_latin(text, key):
    assert region_from_latin(text) == key


def test_gazetteer_knows_cities_and_their_regions():
    places, exact = lookup_cyrillic("ЗАПОРІЖЖЯ")
    assert exact and any(p.category == "М" and p.region == "ZAPORIZHZHIA" for p in places)
    assert any(p.region == "CHERKASY" for p in lookup_latin("CHERKASY"))
    places, exact = lookup_cyrillic("ДНІПРОПЕТРОВСЬК")  # rename resolved
    assert exact and any(p.name == "ДНІПРО" for p in places)


def test_i_letter_confusions_in_city_name():
    # Official web specimen at low resolution: КИЇВ read as КІІВ.
    assert compare_places("М. КІІВ/UKR", "KYIV, KYIV REG, UKRAINE") is Out.MATCH
    assert compare_places("М. ЧЕРНІГИВ/UKR", "CHERNIHIV, CHERNIHIV REG, UKRAINE") is Out.MATCH
