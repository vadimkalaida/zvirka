"""Ukrainian international passport data page (VIZ) reader.

Finds values by their bilingual labels ("Дата видачі/ Date of issue") and takes the text printed
directly below. Fields here have no check digits, so confidence comes from cross-checks:
  * Cyrillic name  -> official transliteration must equal the (check-protected) MRZ name
  * issue date     -> must be exactly 10 (adult) or 4 (child) years before the MRZ expiry
  * authority code -> exactly 4 digits, confident OCR
A failed cross-check lowers confidence (-> "check by eye"); it never substitutes a value.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

from rapidfuzz import fuzz

from zvirka_core.countries import display_name, to_alpha3
from zvirka_core.imaging import crop_box
from zvirka_core.normalize import (
    correct_cyrillic_by_latin,
    fold_to_cyrillic,
    fold_to_latin,
    format_date,
    norm_authority,
    norm_cyrillic_name,
    norm_doc_number,
    norm_latin_name,
    parse_passport_date,
    transliterate_ua,
)
from zvirka_core.ocr.engine import OcrLine

from .models import Confidence, FieldId, FieldValue, Source

ANCHORS = {
    "surname": "surname",
    "given": "given names",
    "birth": "date of birth",
    "sex": "sex",
    "place": "place of birth",
    "issue": "date of issue",
    "authority": "authority",
    "expiry": "date of expiry",
    "number": "passport no",
    "nationality": "nationality",
    "country": "country code",
}

# Ukrainian half of each bilingual label: a second, independent way to find it. At lower
# resolutions the italic English half is often misread (e.g. "Surname" -> "Sигпате").
UA_ANCHORS = {
    "surname": "прізвище",
    "given": "ім'я",
    "birth": "дата народження",
    "sex": "стать",
    "place": "місце народження",
    "issue": "дата видачі",
    "authority": "орган, що видав",
    "expiry": "дата закінчення",
    "number": "номер паспорта",
    "nationality": "громадянство",
    "country": "код держави",
}

# Lower-case Cyrillic glyphs that look like Latin ones in the italic English label text
# (italic и ~ u, г ~ r, п ~ n).
_LABEL_FOLD = str.maketrans("аеорсухкпітмгїјԁи", "aeopcyxknitmrijdu")
# OCR swaps і/и/ї and щ/ш freely; no two labels differ only by these. It also reads Cyrillic
# label letters as their Latin look-alikes ("Hoмер pаспорта", measured), folded back here
# (lower case, as the comparison is; "i" goes straight to "и" like і/ї).
_UA_FOLD = str.maketrans({"і": "и", "ї": "и", "щ": "ш", "’": "'", "ʼ": "'", "`": "'",
                          **dict(zip("aeopcyxkhmtbi", "аеорсухкнмтви", strict=True))})  # fmt: skip
_OCR_CONF_MIN = 0.8
_AUTHORITY_CONF_MIN = 0.95
_ANCHOR_MIN_SCORE = 88


def _label_fold(s: str) -> str:
    return re.sub(r"\s+", " ", s.lower().translate(_LABEL_FOLD))


def _ua_fold(s: str) -> str:
    """Ukrainian label comparison form: lower case, і/ї/и unified (OCR swaps them)."""
    return re.sub(r"\s+", " ", s.lower().translate(_UA_FOLD))


@dataclass
class _Anchor:
    line: object
    x: float  # estimated x where the anchor label starts


def _score(target: str, text: str) -> float:
    if len(text) < len(target) - 1:
        return 0.0  # partial_ratio would match a 1-letter fragment inside the label at 100%
    if target in text:
        return 100.0
    return fuzz.partial_ratio(target, text)


def has_ukrainian_labels(lines) -> bool:
    """True if the Ukrainian half of a data-page label is printed (not just English ones that
    every country's passport uses). Gates the no-MRZ Ukrainian fallback."""
    for key in ("surname", "issue", "given", "birth"):
        target = _ua_fold(UA_ANCHORS[key])
        if any(_score(target, _ua_fold(ln.text)) >= _ANCHOR_MIN_SCORE for ln in lines):
            return True
    return False


def find_anchor(lines, key: str) -> _Anchor | None:
    """Find a label by its English OR its Ukrainian half (whichever reads better)."""
    en_target, ua_target = ANCHORS[key], _ua_fold(UA_ANCHORS[key])
    best = None
    for ln in lines:
        en_text, ua_text = _label_fold(ln.text), _ua_fold(ln.text)
        en_score, ua_score = _score(en_target, en_text), _score(ua_target, ua_text)
        score = max(en_score, ua_score)
        if score < _ANCHOR_MIN_SCORE:
            continue
        if (
            key == "birth"
            and ("place" in en_text or "місце" in ua_text)
            and not ("date" in en_text or "дата" in ua_text)
        ):
            continue  # "Місце народження/Place of birth" is not the birth DATE
        if en_score >= ua_score:
            x = _anchor_x(ln, en_text, en_target)
        else:
            x = _anchor_x(ln, ua_text, ua_target, ukrainian=True)
        if best is None or score > best[0]:
            best = (score, _Anchor(ln, x))
    return best[1] if best else None


def _anchor_x(line, text: str, target: str, ukrainian: bool = False) -> float:
    """x where the bilingual label holding `target` starts.

    Usually one label per OCR line -> the line's x0. When OCR merged two labels into one line
    ("Код держави/Country code Номер паспорта/Passport No."), estimate proportionally. A
    Ukrainian target IS the label start; an English one is preceded by its Ukrainian half,
    roughly the anchor's own length.
    """
    if text.count("/") <= 1:
        return line.x0
    pos = text.find(target)
    if pos < 0:
        aligned = fuzz.partial_ratio_alignment(target, text)
        pos = aligned.dest_start if aligned else 0
    start = pos if ukrainian else max(0, pos - len(target) - 2)
    return line.x0 + (line.x1 - line.x0) * start / max(1, len(text))


# Other printed label words (never values) on Ukrainian passports and ID cards.
_OTHER_LABELS_EN = ("record no", "document no", "nationality", "patronymic", "country code",
                    "holder", "signature", "type", "name")  # fmt: skip
_OTHER_LABELS_UA = ("запис", "документ", "громадянство", "по батькові", "код держави",
                    "підпис", "тип")  # fmt: skip


def _is_label_line(text: str) -> bool:
    if "/" not in text:
        return False
    en, ua = _label_fold(text), _ua_fold(text)
    return (
        any(t in en for t in ANCHORS.values())
        or any(_ua_fold(t) in ua for t in UA_ANCHORS.values())
        or any(t in en for t in _OTHER_LABELS_EN)
        or any(_ua_fold(t) in ua for t in _OTHER_LABELS_UA)
    )


def value_below(lines, anchor: _Anchor):
    """Nearest OCR line directly below the anchor, starting near the anchor's x."""
    a = anchor.line
    h = a.height
    # Never read past the next label in this column: if this field's own value line was not
    # detected, return nothing rather than the NEXT field's value (shifted-row error).
    limit = min(
        (ln.y0 for ln in lines
         if ln is not a and ln.y0 > a.y1 - 0.3 * h and abs(ln.x0 - anchor.x) <= 2.5 * h
         and _is_label_line(ln.text)),
        default=float("inf"),
    )  # fmt: skip
    best = None
    for ln in lines:
        if ln is a or ln.cy >= limit:
            continue
        # Centre-based (robust to tilt, where boxes grow taller and overlap their label).
        if ln.cy <= a.cy + 0.45 * h:
            continue
        dy = max(0.0, ln.y0 - a.y1)
        if dy > 2.2 * h:
            continue
        dx = abs(ln.x0 - anchor.x)
        if dx > 2.5 * h:
            continue
        if _is_label_line(ln.text):
            continue  # another label line, not a value
        key = (dy + dx * 0.5, dx)
        if best is None or key < best[0]:
            best = (key, ln)
    return best[1] if best else None


def _split_bilingual(text: str) -> tuple[str, str]:
    """`ТКАЧЕНКО/TKACHENKO` -> (Cyrillic, Latin)."""
    left, sep, right = text.partition("/")
    return (left.strip(), right.strip()) if sep else (text.strip(), "")


def _reread_cyrillic(engine, image, line) -> str | None:
    """Re-recognize just the part of a `CYR/LAT` value line left of the slash."""
    if engine is None or image is None or "/" not in line.text:
        return None
    frac = line.text.index("/") / max(1, len(line.text))
    x_cut = line.x0 + (line.x1 - line.x0) * frac
    crop = crop_box(image, (line.x0, line.y0, x_cut, line.y1), pad=0.2)
    if crop.size == 0:
        return None
    text, _ = engine.recognize([crop], "eslav")[0]
    return text.strip(" /")


@dataclass
class DataPage:
    fields: dict[FieldId, FieldValue]
    latin_surname: str | None = None
    latin_given: str | None = None
    doc_number: str | None = None
    cyr_surname: str | None = None  # raw Cyrillic halves as read (before any correction)
    cyr_given: str | None = None
    sur_line: object = None
    giv_line: object = None
    # Printed copies of what the MRZ also carries. Used only when there is no MRZ (photo
    # cropped): with an MRZ, its check-digit-protected values stay the source.
    birth: FieldValue | None = None
    expiry: FieldValue | None = None
    nationality: FieldValue | None = None
    country_code: FieldValue | None = None


def read_data_page(
    lines,
    mrz_surname: str | None = None,
    mrz_given: str | None = None,
    mrz_expiry: date | None = None,
    engine=None,
    image=None,
    today: date | None = None,
    *,
    mrz_birth: date | None = None,
    by_shape: bool = False,
) -> DataPage:
    """Read the printed data page, each field via its label.

    `by_shape` (no MRZ only): a field whose label was not found (blurred small print) is looked
    for by the shape of its value instead — see the «label-free» section below.
    """
    out: dict[FieldId, FieldValue] = {}
    page = DataPage(out)

    def value(key: str):
        anchor = find_anchor(lines, key)
        return value_below(lines, anchor) if anchor else None

    # --- names (Cyrillic for the DS-160 native-name field; Latin as a second sighting)
    page.sur_line, page.giv_line = value("surname"), value("given")
    if by_shape and (page.sur_line is None or page.giv_line is None):
        page.sur_line, page.giv_line = _names_by_shape(lines, page.sur_line, page.giv_line)
    if page.sur_line is not None:
        cyr_s, lat_s = _split_bilingual(page.sur_line.text)
        page.cyr_surname, page.latin_surname = cyr_s, norm_latin_name(lat_s) or None
    if page.giv_line is not None:
        cyr_g, lat_g = _split_bilingual(page.giv_line.text)
        page.cyr_given, page.latin_given = cyr_g, norm_latin_name(lat_g) or None
    native = resolve_native_name(page, mrz_surname, mrz_given, engine, image)
    if native is not None:
        out[FieldId.NATIVE_NAME] = native

    # --- sex, printed as "Ж/F" or "Ч/M" (second sighting for the MRZ letter)
    sex_line = value("sex") or (
        _sex_by_content(lines) if mrz_expiry is not None or by_shape else None
    )
    if sex_line is not None:
        sex, both_halves = printed_sex(sex_line.text)
        if sex is not None:
            conf = Confidence.HIGH if both_halves else Confidence.LOW
            out[FieldId.SEX] = FieldValue(sex, conf, Source.DATA_PAGE)

    # --- passport number printed top-right (second sighting for the MRZ number)
    num_line = value("number") or (_number_by_shape(lines) if by_shape else None)
    if num_line is not None:
        page.doc_number = norm_doc_number(num_line.text) or None

    # --- the three dates: by label; without labels, by their order on the page
    birth_line, issue_line, expiry_line = value("birth"), value("issue"), value("expiry")
    if by_shape:
        birth_line, issue_line, expiry_line = _dates_by_position(
            lines, birth_line, issue_line, expiry_line, today
        )

    # --- printed copies of MRZ fields (birth, expiry, nationality, country code)
    nat_line = value("nationality") or (_nationality_by_shape(lines) if by_shape else None)
    printed_expiry = _read_printed_copies(
        page, birth_line, expiry_line, nat_line, value("country"), today
    )

    # --- issue date (cross-checked against MRZ expiry)
    # Content fallbacks only when the MRZ was read (it anchors which document this is), or
    # label-free ones on a page without MRZ (by_shape).
    fallback = mrz_expiry is not None
    issue_line = issue_line or (
        _issue_by_content(lines, mrz_birth, mrz_expiry, today) if fallback else None
    )
    if issue_line is not None:
        issued = parse_passport_date(issue_line.text, "issue", today, mrz_expiry or printed_expiry)
        if issued is None:
            out[FieldId.ISSUE_DATE] = FieldValue(issue_line.text, Confidence.LOW, Source.DATA_PAGE)
        else:
            consistent = mrz_expiry is not None and _validity_ok(issued, mrz_expiry)
            conf = (
                Confidence.HIGH
                if consistent and issue_line.confidence >= _OCR_CONF_MIN
                else Confidence.LOW
            )
            out[FieldId.ISSUE_DATE] = FieldValue(format_date(issued), conf, Source.DATA_PAGE)

    # --- authority code (4 digits)
    auth_line = value("authority")
    if by_shape and auth_line is not None and not _is_four_digits(auth_line.text):
        auth_line = None  # the label's nearest line is no code (blur): not identified
    auth_line = auth_line or (_authority_by_content(lines) if fallback or by_shape else None)
    if auth_line is not None:
        code = norm_authority(_digits_if_four(auth_line.text))
        # No check digit protects this number, so demand a very confident reading: on badly
        # damaged photos digits like 9/8 or 4/2 get misread at 0.7-0.9 confidence (measured).
        if code and auth_line.confidence >= _AUTHORITY_CONF_MIN:
            out[FieldId.AUTHORITY] = FieldValue(code, Confidence.HIGH, Source.DATA_PAGE)
        else:
            out[FieldId.AUTHORITY] = FieldValue(
                code or auth_line.text.strip(), Confidence.LOW, Source.DATA_PAGE
            )

    # --- place of birth (usually region/city + country code, Cyrillic)
    place_line = value("place") or (_place_by_content(lines) if fallback or by_shape else None)
    if place_line is not None:
        cyr, country = _split_bilingual(_restore_place_slash(place_line.text))
        text = norm_cyrillic_place(cyr)
        code = re.sub(r"[^A-Z]", "", country.upper())
        if len(code) == 3:
            text = f"{text}/{code}"  # e.g. "М. ЧЕРКАСИ/UKR" — country code kept for comparison
        conf = Confidence.HIGH if place_line.confidence >= _OCR_CONF_MIN else Confidence.LOW
        out[FieldId.PLACE_OF_BIRTH] = FieldValue(text, conf, Source.DATA_PAGE)
    return page


def _read_printed_copies(page: DataPage, birth_line, expiry_line, nat_line, country_line,
                         today) -> date | None:  # fmt: skip
    """Fill page.birth/expiry/nationality/country_code from the printed page (all LOW: no
    check digit protects them). Returns the printed expiry date, if read."""
    low = lambda text: FieldValue(text, Confidence.LOW, Source.DATA_PAGE)  # noqa: E731
    expiry = None
    for key, line in (("birth", birth_line), ("expiry", expiry_line)):
        if line is None:
            continue
        d = parse_passport_date(line.text, key, today)
        if d is not None:
            setattr(page, key, low(format_date(d)))
            if key == "expiry":
                expiry = d
    if nat_line is not None and (code := _country_from_name(nat_line.text)):
        page.nationality = low(code)
    line = country_line
    if line is not None:
        code = re.sub(r"[^A-Z]", "", fold_to_latin(line.text))
        if len(code) == 3 and display_name(code) != code:  # a real country code
            page.country_code = low(code)
    return expiry


def _country_from_name(text: str) -> str | None:
    """'УКРАЇНА/UKRAINE' -> 'UKR' (Latin half first, the Cyrillic one as a fallback)."""
    cyr, lat = _split_bilingual(text)
    code = to_alpha3(re.sub(r"[^A-Z ]", "", fold_to_latin(lat or cyr)))
    if code is None and fold_to_cyrillic(cyr) in ("УКРАЇНА", "УКРАІНА", "УКРАИНА"):  # і/ї/и swaps
        code = "UKR"
    return code


# Ukrainian half -> sex. The recognizer reads the Cyrillic Ж as K/X now and then (measured on
# the official specimen photo: "K/F") and Ч as the digit 4 (measured on a cropped photo: "4/M").
_SEX_UA = {"Ж": "F", "K": "F", "К": "F", "X": "F", "Х": "F", "Ч": "M", "4": "M"}
# English half; the Cyrillic recognizer may return Latin letters as their Cyrillic twins
# ("М"), and a blurred F as E — Latin or Cyrillic, even "Ё" (measured on the specimen: "Ж/Ё").
_SEX_EN = {"F": "F", "E": "F", "Е": "F", "Ё": "F", "M": "M", "М": "M"}
_SEX_PRINTED = re.compile(r"^\s*([ЖЧKКXХ4])\s*/\s*([FEЕЁMМ])\s*$", re.IGNORECASE)


def printed_sex(text: str) -> tuple[str | None, bool]:
    """'Ж/F' -> ('F', True). The second value says whether both halves were read and agree;
    with only one readable half the result is a likely reading, not a certain one."""
    text = (text or "").strip().upper()
    m = _SEX_PRINTED.match(text)
    if m:
        ua, en = _SEX_UA.get(m.group(1)), _SEX_EN.get(m.group(2))
        if ua == en:
            return ua, True
        return None, False  # halves disagree: no reading at all
    if "/" in text:
        ua_half, _, en_half = text.partition("/")
        ua, en = _SEX_UA.get(ua_half.strip()), _SEX_EN.get(en_half.strip())
        if (ua is None) != (en is None):
            return ua or en, False
    return None, False


def _sex_by_content(lines):
    """No label found: the only short 'Ж/F'-shaped line on the page."""
    hits = [ln for ln in lines if _SEX_PRINTED.match(ln.text.strip().upper())]
    return hits[0] if len(hits) == 1 else None


def _same_latin(a: str | None, b: str | None) -> bool:
    """Latin names equal ignoring separators (MRZ shows hyphens as spaces)."""
    norm = lambda x: re.sub(r"[\s<\-]+", " ", (x or "").upper()).strip()  # noqa: E731
    return bool(norm(a)) and norm(a) == norm(b)


# ------------------------------------------------------------------ content-based fallbacks
# Used only when a field's printed label was not found (small italic labels are the first
# thing to vanish on poor photos). Each accepts a line only if EXACTLY ONE line fits.


def _not_mrz(line) -> bool:
    from .mrz import is_mrz_candidate

    return not is_mrz_candidate(line.text)


def _issue_by_content(lines, birth: date | None, expiry: date | None, today):
    """The data page prints exactly three dates; birth and expiry are known from the MRZ."""
    if birth is None or expiry is None:
        return None
    candidates = []
    for ln in filter(_not_mrz, lines):
        if parse_passport_date(ln.text, "birth", today) == birth:
            continue
        if parse_passport_date(ln.text, "expiry", today) == expiry:
            continue
        if parse_passport_date(ln.text, "issue", today, expiry) is not None:
            candidates.append(ln)
    return candidates[0] if len(candidates) == 1 else None


def _authority_by_content(lines):
    """The only standalone 4-digit number on the page (dates use 2-digit years, the record
    number has 13 digits, the passport number contains letters)."""
    candidates = [
        ln for ln in filter(_not_mrz, lines)
        if re.fullmatch(r"\d{4}", re.sub(r"\s", "", _digits_if_four(ln.text)))
    ]  # fmt: skip
    return candidates[0] if len(candidates) == 1 else None


_PLACE_TAIL = re.compile(r"/\s*[A-ZА-Я]{3}\s*$")


def _place_by_content(lines):
    """The only Cyrillic line ending in a 3-letter country code ("М. ЧЕРКАСИ/UKR")."""
    candidates = [
        ln for ln in filter(_not_mrz, lines)
        if _has_country_tail(_restore_place_slash(ln.text))
        and re.search(r"[А-ЯІЇЄҐа-яіїєґ]", ln.text)
    ]  # fmt: skip
    return candidates[0] if len(candidates) == 1 else None


def _has_country_tail(text: str) -> bool:
    """Ends in '/' + a REAL country code — not a label like «Стать/Sex» (measured: "Статы/Seх")."""
    m = _PLACE_TAIL.search(text.upper())
    if m is None:
        return False
    for tail in (m.group(0), m.group(0).translate(_CODE_SOUND)):
        code = re.sub(r"[^A-Z]", "", fold_to_latin(tail))
        if len(code) == 3 and display_name(code) != code:
            return True
    return False


# The Cyrillic recognizer also spells a Latin code by sound, not shape: "/UKR" read as "/УКР"
# or "/УКR" (measured), which plain look-alike folding turns into the non-codes YKP / YKR.
_CODE_SOUND = str.maketrans("УР", "UR")


def _restore_place_slash(text: str) -> str:
    """'М. ПРИМОРСЬКУК' (slash lost, UKR read as УК) -> 'М. ПРИМОРСЬК/UKR'."""
    if "/" in text:
        return text
    t = text.strip()
    m = re.match(r"^(.*[А-ЯІЇЄҐ'.])\s*(UKR|УКР|YKR|УКR|UКR)$", t)
    if m:
        return f"{m.group(1)}/UKR"
    # Two-letter remnant ("UKR" read as "УК"): only if what remains is a known place and the
    # whole string is not (a real name could end in "УК").
    m = re.match(r"^(.*[А-ЯІЇЄҐ'.])\s*(УК|UK|УK|UК)$", t)
    if m:
        from zvirka_core.places import lookup_cyrillic, parse_passport_place

        head, whole = parse_passport_place(m.group(1)), parse_passport_place(t)
        if (head.settlement and lookup_cyrillic(head.settlement)[1]
                and not (whole.settlement and lookup_cyrillic(whole.settlement)[1])):  # fmt: skip
            return f"{m.group(1)}/UKR"
    return text


# ------------------------------------------------------------------ label-free (no MRZ)
# Blurred photos without MRZ: the small italic labels are unreadable, the big values are not.
# Only for fields their label did not give; a field is taken only when exactly one reading
# fits, and (no MRZ) everything stays LOW: it can confirm a DS-160 value, never contradict it.

_PASSPORT_NO = re.compile(r"[A-Z]{2}\d{6}")
_RECORD_NO = re.compile(r"\d{8}-\d{5}")  # «Запис №»: birth date YYYYMMDD + 5 digits
_DATE_KEYS = ("birth", "issue", "expiry")


def looks_like_ua_data_page(lines) -> bool:
    """Labels unreadable: at least two KINDS of value only a Ukrainian data page prints."""
    texts = [ln.text for ln in filter(_not_mrz, lines)]
    signals = (
        any(_name_pair(t) for t in texts),
        any(_is_date_line(t) and re.search(r"[А-ЯІЇЄҐ]", t.upper()) for t in texts),  # «БЕР/MAR»
        any(_RECORD_NO.fullmatch(t.strip()) for t in texts),
        any("/" in t and _country_from_name(t) == "UKR" for t in texts),
        _place_by_content(lines) is not None,
    )
    return sum(signals) >= 2


def _name_pair(text: str) -> bool:
    """'ІВАНЕНКО/IVANENKO': Cyrillic and Latin halves that agree by official transliteration."""
    if text.count("/") != 1 or re.search(r"\d", text):
        return False
    cyr, lat = _split_bilingual(text)
    letters = [ch for ch in text if ch.isalpha()]
    if sum(ch.islower() for ch in letters) * 3 > len(letters):
        return False  # a label ("Тип/ Type", Typ ~ Type): names are printed in capitals
    c, latin = norm_cyrillic_name(cyr), norm_latin_name(lat)
    if len(c) < 2 or len(latin) < 2 or len(latin) == 3 or to_alpha3(latin):
        return False  # a place's country code ("/UKR") or the nationality ("УКРАЇНА/UKRAINE")
    return fuzz.ratio(transliterate_ua(c), latin) >= 80


def _names_by_shape(lines, sur, giv):
    """Surname and given-name lines are the name pairs, surname above given name."""
    pairs = sorted(
        (ln for ln in filter(_not_mrz, lines)
         if ln is not sur and ln is not giv and _name_pair(ln.text)),
        key=lambda ln: ln.cy,
    )  # fmt: skip
    if sur is None and giv is None:
        return (pairs[0], pairs[1]) if len(pairs) == 2 else (None, None)
    if sur is None:
        above = [ln for ln in pairs if ln.cy < giv.cy]
        return (above[0] if len(above) == 1 else None), giv
    below = [ln for ln in pairs if ln.cy > sur.cy]
    return sur, (below[0] if len(below) == 1 else None)


def _is_date_line(text: str) -> bool:
    return parse_passport_date(text, "issue") is not None


def _dates_by_position(lines, birth, issue, expiry, today):
    """The page prints birth, issue and expiry dates top to bottom. Lines their labels did not
    give are taken by that order — only if the result obeys the passport's own rule (expiry
    exactly 10 or 4 years after issue, birth before issue); otherwise nothing is added."""
    # A labelled value that is no date may be a fragment ("19" of "19 ЛИС/NOV 31"): join its
    # row; still no date -> the label did not identify it.
    birth, issue, expiry = (_as_date_line(lines, ln) for ln in (birth, issue, expiry))
    found = dict(zip(_DATE_KEYS, (birth, issue, expiry), strict=True))
    if all(found.values()):
        return birth, issue, expiry
    slots = _date_slots(_date_lines(lines), found)
    if slots is None:
        return birth, issue, expiry
    exp = parse_passport_date(slots["expiry"].text, "expiry", today)
    iss = parse_passport_date(slots["issue"].text, "issue", today, exp)
    if not (exp and iss and _validity_ok(iss, exp)):
        return birth, issue, expiry
    if slots.get("birth") is not None:
        born = parse_passport_date(slots["birth"].text, "birth", today)
        if born is None or born >= iss:
            return birth, issue, expiry
    return tuple(slots.get(k) for k in _DATE_KEYS)


def _date_slots(dated, found):
    """Date lines -> {slot: line}, consistent with the slots their labels already gave."""
    if len(dated) == 3:
        slots = dict(zip(_DATE_KEYS, dated, strict=True))
    elif len(dated) == 2:
        known = [k for k, ln in found.items() if ln is not None]
        if not known:
            slots = {"issue": dated[0], "expiry": dated[1]}  # birth line unread
        elif known == ["issue"] and any(ln.box == found["issue"].box for ln in dated):
            other = dated[1] if dated[0].box == found["issue"].box else dated[0]
            slot = "birth" if other.cy < found["issue"].cy else "expiry"
            slots = {"issue": found["issue"], slot: other}
        else:
            return None
        if "issue" not in slots or "expiry" not in slots:
            return None  # the 10-year rule needs both
    else:
        return None
    if any(ln is not None and (k not in slots or slots[k].box != ln.box)
           for k, ln in found.items()):  # fmt: skip
        return None  # a labelled date sits where the page order says another one should
    return slots


_ROW_GAP = 1.5  # max gap between OCR fragments of one value, in line heights


def _join_row(lines, line):
    """`line` with the fragments right next to it on its row ("19" + "ЛИС/NOV" + "31"): never
    labels, complete dates or anything further than _ROW_GAP line heights (another column)."""
    row = [line]
    grown = True
    while grown:
        grown = False
        x0, x1 = min(ln.x0 for ln in row), max(ln.x1 for ln in row)
        for ln in filter(_not_mrz, lines):
            if any(ln is r for r in row) or _is_label_line(ln.text) or _is_date_line(ln.text):
                continue
            h = max(line.height, ln.height)
            if abs(ln.cy - line.cy) > 0.5 * h:
                continue  # another row
            # Beside the row (its centre outside it; blurred boxes overlap a little), and close.
            if ln.cx > x1:
                gap = ln.x0 - x1
            elif ln.cx < x0:
                gap = x0 - ln.x1
            else:
                continue  # on top of the row, not next to it
            if gap <= _ROW_GAP * h:
                row.append(ln)
                grown = True
    if len(row) == 1:
        return line
    row.sort(key=lambda ln: ln.x0)
    box = (min(ln.x0 for ln in row), min(ln.y0 for ln in row),
           max(ln.x1 for ln in row), max(ln.y1 for ln in row))  # fmt: skip
    return OcrLine(" ".join(ln.text for ln in row), box, min(ln.confidence for ln in row))


def _as_date_line(lines, line):
    if line is None or _is_date_line(line.text):
        return line
    joined = _join_row(lines, line)
    return joined if _is_date_line(joined.text) else None


def _date_lines(lines):
    """Every date printed on the page (fragments joined), top to bottom."""
    out = {}
    for ln in filter(_not_mrz, lines):
        if _is_label_line(ln.text):
            continue
        date_line = _as_date_line(lines, ln)
        if date_line is not None:
            out.setdefault(date_line.box, date_line)
    return sorted(out.values(), key=lambda ln: ln.cy)


def _is_four_digits(text: str) -> bool:
    return bool(re.fullmatch(r"\d{4}", re.sub(r"\s", "", _digits_if_four(text))))


def _number_by_shape(lines):
    """The only 'two letters + six digits' token (Ukrainian passport number)."""
    hits = [ln for ln in filter(_not_mrz, lines)
            if _PASSPORT_NO.fullmatch(re.sub(r"\s", "", fold_to_latin(ln.text)))]  # fmt: skip
    return hits[0] if len(hits) == 1 else None


def _nationality_by_shape(lines):
    """The only bilingual line naming a country ("УКРАЇНА/UKRAINE")."""
    hits = [ln for ln in filter(_not_mrz, lines) if "/" in ln.text and _country_from_name(ln.text)]
    return hits[0] if len(hits) == 1 else None


def _native_name(cyr_s: str, cyr_g: str, lat_s: str | None, lat_g: str | None) -> FieldValue:
    s, g = norm_cyrillic_name(cyr_s), norm_cyrillic_name(cyr_g)
    display = f"{s} {g}".strip()
    consistent = _same_latin(transliterate_ua(s), lat_s) and _same_latin(transliterate_ua(g), lat_g)
    return FieldValue(display, Confidence.HIGH if consistent else Confidence.LOW, Source.DATA_PAGE)


def resolve_native_name(page: DataPage, lat_s, lat_g, engine=None, image=None):
    """Cyrillic full name, verified against the trusted Latin name (official transliteration).

    1. as read; 2. Cyrillic half re-read on its own; 3. look-alike correction guided by the
    Latin name (only when exactly one candidate fits). Unverifiable -> LOW confidence.
    """
    if page.cyr_surname is None or page.cyr_given is None:
        return None
    native = _native_name(page.cyr_surname, page.cyr_given, lat_s, lat_g)
    if native.confidence is Confidence.HIGH or not (lat_s and lat_g):
        return native
    alt_s = _reread_cyrillic(engine, image, page.sur_line) or page.cyr_surname
    alt_g = _reread_cyrillic(engine, image, page.giv_line) or page.cyr_given
    alt = _native_name(alt_s, alt_g, lat_s, lat_g)
    if alt.confidence is Confidence.HIGH:
        return alt
    fixed = []
    for candidates, latin in (((page.cyr_surname, alt_s), lat_s), ((page.cyr_given, alt_g), lat_g)):
        fixes = {f for c in candidates if (f := correct_cyrillic_by_latin(c, latin))}
        # Readings that differ only by an apostrophe (often dropped by OCR) are the same name.
        if len({f.replace("'", "") for f in fixes}) != 1:
            return native
        fixed.append(max(fixes, key=lambda f: f.count("'")))
    return FieldValue(" ".join(fixed), Confidence.HIGH, Source.DATA_PAGE)


def _validity_ok(issued: date, expiry: date) -> bool:
    for years in (10, 4):
        try:
            if issued.replace(year=issued.year + years) == expiry:
                return True
        except ValueError:  # 29 Feb
            continue
    return False


def _digits_if_four(text: str) -> str:
    t = re.sub(r"\s", "", text)
    if len(t) == 4:
        return t.translate(str.maketrans("OoIlZSB", "0011258"))
    return t


def norm_cyrillic_place(s: str) -> str:
    from zvirka_core.normalize import fold_to_cyrillic

    s = fold_to_cyrillic(s)
    s = re.sub(r"[^А-ЯҐЄІЇЬ'.\- ]", "", s)
    return re.sub(r"\s+", " ", s).strip(" .")
