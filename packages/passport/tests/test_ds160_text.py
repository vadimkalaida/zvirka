from passcheck.ds160 import extract_from_text, match_label
from passcheck.models import FieldId

TAB_PASTE = """Name Provided:\tIVANENKO, OLENA
Full Name in Native Alphabet:\tІВАНЕНКО ОЛЕНА
Sex:\tFEMALE
Marital Status:\tMARRIED
Date of Birth:\t05 APRIL 1988
Country/Region of Birth:\tKYIV, KYIV REG, UKRAINE
Country/Region of Origin (Nationality):\tUKRAINE
National Identification Number:\t9988776655
Passport/Travel Document Number:\tAB123456
Country/Authority that Issued Passport/Travel Document:\tUKRAINE
City where issued:\t8012
Issuance Date:\t13 MARCH 2026
Expiration Date:\t13 MARCH 2036
"""

NEWLINE_PASTE = """Edit Personal Information 1
Name Provided:
IVANENKO, OLENA
Full Name in Native Alphabet:
ІВАНЕНКО ОЛЕНА
Sex:
FEMALE
Marital Status:
MARRIED
Date of Birth:
05 APRIL 1988
Country/Region of Birth:
KYIV, KYIV REG,
UKRAINE
Country/Region of Origin (Nationality):
UKRAINE
National Identification Number:
9988776655
Passport/Travel Document Number:
AB123456
Country/Authority that Issued Passport/Travel Document:
UKRAINE
City where issued:
8012
Issuance Date:
13 MARCH 2026
Expiration Date:
13 MARCH 2036
Next: Travel
"""

EXPECTED = {
    FieldId.SURNAME: "IVANENKO",
    FieldId.GIVEN_NAMES: "OLENA",
    FieldId.NATIVE_NAME: "ІВАНЕНКО ОЛЕНА",
    FieldId.SEX: "FEMALE",
    FieldId.BIRTH_DATE: "05 APRIL 1988",
    FieldId.PLACE_OF_BIRTH: "KYIV, KYIV REG, UKRAINE",
    FieldId.NATIONALITY: "UKRAINE",
    FieldId.DOC_NUMBER: "AB123456",
    FieldId.ISSUING_COUNTRY: "UKRAINE",
    FieldId.AUTHORITY: "8012",
    FieldId.ISSUE_DATE: "13 MARCH 2026",
    FieldId.EXPIRY_DATE: "13 MARCH 2036",
}


def test_tab_separated_paste():  # covers AE6
    assert extract_from_text(TAB_PASTE).fields == EXPECTED


def test_newline_separated_paste_matches_tab_paste():  # covers AE6
    assert extract_from_text(NEWLINE_PASTE).fields == EXPECTED


def test_non_compared_fields_are_dropped():  # R8
    fields = extract_from_text(TAB_PASTE).fields
    assert "9988776655" not in fields.values()
    assert "MARRIED" not in fields.values()


def test_windows_line_endings_and_nbsp():
    text = TAB_PASTE.replace("\n", "\r\n").replace("IVANENKO, OLENA", "IVANENKO, OLENA")
    assert extract_from_text(text).fields[FieldId.GIVEN_NAMES] == "OLENA"


def test_text_without_ds160_labels_yields_empty_record():
    assert extract_from_text("Hello\nthis is not a DS-160 page").empty


def test_partial_paste_only_contains_present_fields():
    r = extract_from_text("Passport/Travel Document Number:\tAB123456\n")
    assert r.fields == {FieldId.DOC_NUMBER: "AB123456"}


def test_conflicting_values_across_pastes_are_flagged():
    from passcheck.models import Ds160Record

    a = extract_from_text("Date of Birth:\t05 APRIL 1988\n")
    b = extract_from_text("Date of Birth:\t06 APRIL 1988\n")
    merged = Ds160Record()
    merged.merge(a)
    merged.merge(b)
    assert merged.conflicts[FieldId.BIRTH_DATE] == ["05 APRIL 1988", "06 APRIL 1988"]


def test_label_matching_tolerates_ocr_noise():
    assert match_label("Passport/Travel Document Numbe:")[1] is FieldId.DOC_NUMBER
    assert match_label("Date of Birth")[1] is FieldId.BIRTH_DATE
    assert match_label("Sex:")[1] is FieldId.SEX
    assert match_label("Completely unrelated text") is None
