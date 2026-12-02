from passcheck.compare import compare
from passcheck.models import (
    Confidence,
    Ds160Record,
    FieldId,
    FieldValue,
    PassportRecord,
    Reason,
    Source,
    Status,
    Verdict,
)

H, L, X = Confidence.HIGH, Confidence.LOW, Confidence.FAILED


def fv(text, conf=H, source=Source.MRZ, note=None):
    return FieldValue(text, conf, source, note)


def ua_passport(**overrides):
    fields = {
        FieldId.SURNAME: fv("IVANENKO"),
        FieldId.GIVEN_NAMES: fv("OLENA"),
        FieldId.NATIVE_NAME: fv("ІВАНЕНКО ОЛЕНА", source=Source.DATA_PAGE),
        FieldId.SEX: fv("F"),
        FieldId.BIRTH_DATE: fv("05.04.1988"),
        FieldId.PLACE_OF_BIRTH: fv("М. КИЇВ", source=Source.DATA_PAGE),
        FieldId.NATIONALITY: fv("UKR"),
        FieldId.DOC_NUMBER: fv("AB123456"),
        FieldId.ISSUING_COUNTRY: fv("UKR"),
        FieldId.AUTHORITY: fv("8012", source=Source.DATA_PAGE),
        FieldId.ISSUE_DATE: fv("13.03.2026", source=Source.DATA_PAGE),
        FieldId.EXPIRY_DATE: fv("13.03.2036"),
    }
    fields.update(overrides)
    return PassportRecord(
        fields=fields, issuing_state="UKR", doc_format="TD3", mrz_valid=True,
        ukrainian_data_page=True,
    )  # fmt: skip


def ds160(**overrides):
    fields = {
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
    for k, v in overrides.items():
        if v is None:
            fields.pop(k)
        else:
            fields[k] = v
    return Ds160Record(fields=fields)


def row(result, fid):
    return next(r for r in result.rows if r.field is fid)


def test_everything_matches():
    res = compare(ds160(), ua_passport())
    assert res.verdict is Verdict.ALL_MATCH
    assert all(r.status is Status.MATCH for r in res.rows)
    assert len(res.rows) == 12


def test_birth_date_formats_match():  # covers AE1
    res = compare(ds160(**{FieldId.BIRTH_DATE: "05 APRIL 1988"}), ua_passport())
    assert row(res, FieldId.BIRTH_DATE).status is Status.MATCH


def test_passport_number_typo_is_mismatch_with_both_values():  # covers AE2
    res = compare(ds160(**{FieldId.DOC_NUMBER: "AB123457"}), ua_passport())
    r = row(res, FieldId.DOC_NUMBER)
    assert r.status is Status.MISMATCH
    assert (r.ds160, r.passport) == ("AB123457", "AB123456")
    assert res.verdict is Verdict.HAS_MISMATCH


def test_failed_check_digit_is_never_a_match():  # covers AE3
    pp = ua_passport(**{FieldId.DOC_NUMBER: fv("AB123456", X)})
    r = row(compare(ds160(), pp), FieldId.DOC_NUMBER)
    assert r.status is Status.CHECK and r.reason is Reason.CHECK_DIGIT_FAILED


def test_no_fuzzy_forgiveness_for_names():
    res = compare(ds160(**{FieldId.GIVEN_NAMES: "OLENNA"}), ua_passport())
    assert row(res, FieldId.GIVEN_NAMES).status is Status.MISMATCH


def test_name_separators_are_format_only():
    pp = ua_passport(**{FieldId.SURNAME: fv("KOVAL SHEVCHENKO")})
    res = compare(ds160(**{FieldId.SURNAME: "KOVAL-SHEVCHENKO"}), pp)
    assert row(res, FieldId.SURNAME).status is Status.MATCH


def test_truncated_mrz_name_is_check():
    pp = ua_passport(**{FieldId.GIVEN_NAMES: fv("OLENA MARIIA OLEKS")})
    pp.name_truncated = True
    res = compare(ds160(**{FieldId.GIVEN_NAMES: "OLENA MARIIA OLEKSANDRIVNA"}), pp)
    r = row(res, FieldId.GIVEN_NAMES)
    assert r.status is Status.CHECK and r.reason is Reason.NAME_TRUNCATED


def test_low_confidence_reading_equal_to_ds160_matches():
    pp = ua_passport(**{FieldId.SURNAME: fv("IVANENKO", L)})
    assert row(compare(ds160(), pp), FieldId.SURNAME).status is Status.MATCH


def test_low_confidence_reading_different_from_ds160_is_check_not_mismatch():
    pp = ua_passport(**{FieldId.SURNAME: fv("IVANFNKO", L)})
    r = row(compare(ds160(), pp), FieldId.SURNAME)
    assert r.status is Status.CHECK and r.reason is Reason.UNREADABLE


def test_native_name_typo_is_mismatch_when_reading_is_mrz_consistent():
    res = compare(ds160(**{FieldId.NATIVE_NAME: "ІВАНЕНКО ОЛЕНАА"}), ua_passport())
    assert row(res, FieldId.NATIVE_NAME).status is Status.MISMATCH


def test_native_name_with_uncertain_reading_is_check():
    pp = ua_passport(**{FieldId.NATIVE_NAME: fv("ІВАНЕНКО ОПЕНА", L, Source.DATA_PAGE)})
    assert row(compare(ds160(), pp), FieldId.NATIVE_NAME).status is Status.CHECK


def test_native_name_homoglyphs_and_apostrophes_match():
    pp = ua_passport(**{FieldId.NATIVE_NAME: fv("ТКАЧЕНКО МАР’ЯНА", source=Source.DATA_PAGE)})
    res = compare(ds160(**{FieldId.NATIVE_NAME: "TKAЧЕНКО МАР'ЯНА"}), pp)
    assert row(res, FieldId.NATIVE_NAME).status is Status.MATCH


def test_native_name_difference_invisible_to_transliteration_is_check():
    # Real eval false alarm: ЮРІЙ read as ЮРЇЙ; both transliterate to YURII.
    pp = ua_passport(**{FieldId.NATIVE_NAME: fv("ЦИБУЛЬСЬКИЙ ЮРЇЙ", source=Source.DATA_PAGE)})
    res = compare(ds160(**{FieldId.NATIVE_NAME: "ЦИБУЛЬСЬКИЙ ЮРІЙ"}), pp)
    assert row(res, FieldId.NATIVE_NAME).status is Status.CHECK


def test_native_name_apostrophe_dropped_by_ocr_still_matches():
    pp = ua_passport(**{FieldId.NATIVE_NAME: fv("ТКАЧЕНКО МАРЯНА", source=Source.DATA_PAGE)})
    res = compare(ds160(**{FieldId.NATIVE_NAME: "ТКАЧЕНКО МАР'ЯНА"}), pp)
    assert row(res, FieldId.NATIVE_NAME).status is Status.MATCH


def test_sex_and_country_formats_match():
    res = compare(ds160(), ua_passport())
    assert row(res, FieldId.SEX).status is Status.MATCH
    assert row(res, FieldId.NATIONALITY).passport == "UKRAINE (UKR)"


def test_wrong_country_is_mismatch():
    res = compare(ds160(**{FieldId.NATIONALITY: "POLAND"}), ua_passport())
    assert row(res, FieldId.NATIONALITY).status is Status.MISMATCH


def test_unknown_country_name_is_check():
    res = compare(ds160(**{FieldId.NATIONALITY: "ATLANTIS"}), ua_passport())
    assert row(res, FieldId.NATIONALITY).reason is Reason.UNPARSEABLE_DS160


def test_missing_passport_page_screenshot_gives_check_rows():
    missing = {fid: None for fid in (FieldId.DOC_NUMBER, FieldId.ISSUE_DATE, FieldId.EXPIRY_DATE,
                                     FieldId.AUTHORITY, FieldId.ISSUING_COUNTRY)}  # fmt: skip
    res = compare(ds160(**missing), ua_passport())
    assert row(res, FieldId.DOC_NUMBER).reason is Reason.NOT_IN_DS160
    assert res.verdict is Verdict.NEEDS_REVIEW


def test_conflicting_ds160_values_are_check():
    ds = ds160()
    ds.conflicts[FieldId.BIRTH_DATE] = ["05 APRIL 1988", "06 APRIL 1988"]
    r = row(compare(ds, ua_passport()), FieldId.BIRTH_DATE)
    assert r.status is Status.CHECK and r.reason is Reason.DS160_CONFLICT


def test_foreign_document_data_page_fields_are_check():  # covers AE4
    pp = ua_passport()
    for fid in (FieldId.NATIVE_NAME, FieldId.ISSUE_DATE, FieldId.AUTHORITY, FieldId.PLACE_OF_BIRTH):
        del pp.fields[fid]
    pp.ukrainian_data_page = False
    pp.issuing_state = "POL"
    res = compare(ds160(), pp)
    for fid in (FieldId.NATIVE_NAME, FieldId.ISSUE_DATE, FieldId.AUTHORITY):
        r = row(res, fid)
        assert r.status is Status.CHECK and r.reason is Reason.NOT_ON_DOCUMENT
    assert row(res, FieldId.BIRTH_DATE).status is Status.MATCH


def _place_row(passport_text, ds_text, conf=H):
    pp = ua_passport(**{FieldId.PLACE_OF_BIRTH: fv(passport_text, conf, Source.DATA_PAGE)})
    return row(compare(ds160(**{FieldId.PLACE_OF_BIRTH: ds_text}), pp), FieldId.PLACE_OF_BIRTH)


def test_place_same_city_matches():
    r = _place_row("М. ЗАПОРІЖЖЯ/UKR", "ZAPORIZHZHIA, ZAPORIZHZHIA REG, UKRAINE")
    assert r.status is Status.MATCH


def test_place_different_known_cities_is_mismatch():
    r = _place_row("М.ЧЕРКАСИ/UKR", "ZAPORIZHZHIA, ZAPORIZHZHIA REG, UKRAINE")
    assert r.status is Status.MISMATCH


def test_place_different_cities_with_uncertain_reading_is_check():
    r = _place_row("М.ЧЕРКАСИ/UKR", "ZAPORIZHZHIA, ZAPORIZHZHIA REG, UKRAINE", conf=L)
    assert r.status is Status.CHECK


def test_place_region_only_passport():
    r = _place_row("ЗАПОРІЗЬКА ОБЛ/UKR", "ZAPORIZHZHIA, ZAPORIZHZHIA REG, UKRAINE")
    assert r.status is Status.MATCH and r.reason is Reason.PLACE_REGION_MATCH
    r = _place_row("ЛЬВІВСЬКА ОБЛ/UKR", "ZAPORIZHZHIA, ZAPORIZHZHIA REG, UKRAINE")
    assert r.status is Status.MISMATCH


def test_place_ds160_region_inconsistent_with_city():
    r = _place_row("М. ДРОГОБИЧ/UKR", "DROHOBYCH, ZAPORIZHZHIA REG, UKRAINE")
    assert r.status is Status.CHECK and r.reason is Reason.PLACE_DS160_REGION


def test_place_unknown_village_is_check():
    r = _place_row("С. НЕІСНУЮЧЕСЕЛО/UKR", "NEISNUIUCHESELO, LVIV REG, UKRAINE")
    assert r.status is Status.MATCH  # exact transliteration still confirms
    r = _place_row("С. НЕІСНУЮЧЕСЕЛО/UKR", "SOMEWHERE, LVIV REG, UKRAINE")
    assert r.status is Status.CHECK and r.reason is Reason.PLACE_UNKNOWN


def test_unparseable_ds160_date_is_check():
    res = compare(ds160(**{FieldId.BIRTH_DATE: "05 APRLL 1988"}), ua_passport())
    assert row(res, FieldId.BIRTH_DATE).reason is Reason.UNPARSEABLE_DS160


def test_unreadable_passport_gives_error_verdict_and_no_rows():  # covers AE5
    res = compare(ds160(), PassportRecord())
    assert res.verdict is Verdict.PASSPORT_UNREADABLE and res.rows == ()


def test_empty_ds160_gives_error_verdict():
    res = compare(Ds160Record(), ua_passport())
    assert res.verdict is Verdict.NO_DS160_FIELDS


def test_sex_forms_written_differently_match():
    # passport "F" (MRZ) / "Ж/F" (page) vs DS-160 "FEMALE", "Female", "F"
    for ds_value in ("FEMALE", "Female", "F"):
        r = row(compare(ds160(**{FieldId.SEX: ds_value}), ua_passport()), FieldId.SEX)
        assert r.status is Status.MATCH, ds_value
    pp = ua_passport(**{FieldId.SEX: fv("M")})
    assert row(compare(ds160(**{FieldId.SEX: "MALE"}), pp), FieldId.SEX).status is Status.MATCH
    assert row(compare(ds160(), pp), FieldId.SEX).status is Status.MISMATCH


def test_guessed_sex_letter_matches_or_asks_but_never_alarms():
    pp = ua_passport(**{FieldId.SEX: fv("F", L)})  # MRZ "E" read as a likely F
    assert row(compare(ds160(), pp), FieldId.SEX).status is Status.MATCH
    male = ds160(**{FieldId.SEX: "MALE"})
    assert row(compare(male, pp), FieldId.SEX).status is Status.CHECK
