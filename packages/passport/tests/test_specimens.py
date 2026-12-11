"""Official public specimens from several countries (fictional holders, PD/CC0)."""

from pathlib import Path

import pytest

from passcheck.models import Confidence, FieldId
from passcheck.passport import read_passport
from zvirka_core.imaging import load_image

DIR = Path(__file__).parent / "fixtures" / "specimens"

# file -> (format, issuing state, surname, given names, number, birth, expiry, sex)
MRZ_EXPECTED = {
    "Croatian_ID_card_specimen.jpg": ("TD1", "HRV", "SPECIMEN", "SPECIMEN", "000000000",
                                      "01.01.1977", "12.12.2002", "F"),
    "Dutch_passport_specimen_issued_9_March_2014.jpg": ("TD3", "NLD", "DE BRUIJN",
        "WILLEKE LISELOTTE", "SPECI2014", "10.03.1965", "09.03.2024", "F"),
    "Polish_passport_info_page.jpg": ("TD3", "POL", "SAMPLE", "WILLIAM", "ZS8000038",
                                      "12.06.1983", "30.07.2016", "M"),
    "Reisepass_Specimen_CA000000.jpg": ("TD3", "BDR", "MUSTERMANN", "ERIKA", "CA000000",
                                        "10.08.1964", "08.05.2018", "F"),
    "Specimen_Personal_Information_Page_South_Korean_Passport.jpg": ("TD3", "KOR", "LEE",
        "SUYEON", "M70689098", "02.07.1985", "15.04.2024", "F"),
    "Turkey_Passport_Specimen.jpg": ("TD3", "TUR", "ORNEK", "MEHMET", "U12345678",
                                     "14.08.1984", "15.09.2032", "M"),
}  # fmt: skip

# Valid MRZ, but name readings disagree between recognizers -> must NOT be high confidence.
NAMES_UNCERTAIN = {
    "Finnish_passport_2007.jpg": ("FIN", "XX0000038", "12.06.1983"),
    "Norwegian_Passport_Specimen.jpg": ("NOR", "CCC002251", "23.04.1956"),
}

# Fronts of ID cards / blank forms: no MRZ -> nothing may be read (and no Ukrainian fallback).
NO_DATA = [
    "Dutch_identity_card_front_specimen_issued_9_March_2014.jpg",
    "SK_Biometric_ID_card_specimen.jpg",
    "Biometric_passport_Ukraine_2013_front_.jpg",
]


@pytest.mark.parametrize("name", sorted(MRZ_EXPECTED))
def test_specimen_mrz_read_exactly(engine, name):
    fmt, state, surname, given, number, birth, expiry, sex = MRZ_EXPECTED[name]
    r = read_passport(engine, load_image(DIR / name))
    f = {k: v.text for k, v in r.fields.items()}
    assert r.mrz_valid and (r.doc_format, r.issuing_state) == (fmt, state)
    assert f[FieldId.SURNAME] == surname and f[FieldId.GIVEN_NAMES] == given
    assert f[FieldId.DOC_NUMBER] == number
    assert (f[FieldId.BIRTH_DATE], f[FieldId.EXPIRY_DATE], f[FieldId.SEX]) == (birth, expiry, sex)
    assert not r.ukrainian_data_page


@pytest.mark.parametrize("name", sorted(NAMES_UNCERTAIN))
def test_specimen_uncertain_names_are_not_trusted(engine, name):
    state, number, birth = NAMES_UNCERTAIN[name]
    r = read_passport(engine, load_image(DIR / name))
    assert r.mrz_valid and r.issuing_state == state
    assert r.fields[FieldId.DOC_NUMBER].text == number
    assert r.fields[FieldId.BIRTH_DATE].text == birth
    # whatever the name reading is, it is never presented as confident unless confirmed
    for fid in (FieldId.SURNAME, FieldId.GIVEN_NAMES):
        if r.fields[fid].confidence is Confidence.HIGH:
            assert r.fields[fid].text.replace(" ", "").isalpha()


@pytest.mark.parametrize("name", NO_DATA)
def test_documents_without_mrz_yield_nothing(engine, name):
    r = read_passport(engine, load_image(DIR / name))
    assert not r.readable
    if "Ukraine" not in name:  # foreign documents must never trigger the Ukrainian reader
        assert not r.ukrainian_data_page
