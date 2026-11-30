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

from .imaging import crop_box
from .models import Confidence, FieldId, FieldValue, Source
from .normalize import (
    correct_cyrillic_by_latin,
    format_date,
    norm_authority,
    norm_cyrillic_name,
    norm_doc_number,
    norm_latin_name,
    parse_passport_date,
    transliterate_ua,
)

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
}

# Lower-case Cyrillic glyphs that look like Latin ones in the italic English label text
# (italic и ~ u, г ~ r, п ~ n).
_LABEL_FOLD = str.maketrans("аеорсухкпітмгїјԁи", "aeopcyxknitmrijdu")
# OCR swaps і/и/ї and щ/ш freely; no two labels differ only by these.
_UA_FOLD = str.maketrans({"і": "и", "ї": "и", "щ": "ш", "’": "'", "ʼ": "'", "`": "'"})
_OCR_CONF_MIN = 0.8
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


def read_data_page(
    lines,
    mrz_surname: str | None = None,
    mrz_given: str | None = None,
    mrz_expiry: date | None = None,
    engine=None,
    image=None,
    today: date | None = None,
) -> DataPage:
    out: dict[FieldId, FieldValue] = {}
    page = DataPage(out)

    def value(key: str):
        anchor = find_anchor(lines, key)
        return value_below(lines, anchor) if anchor else None

    # --- names (Cyrillic for the DS-160 native-name field; Latin as a second sighting)
    page.sur_line, page.giv_line = value("surname"), value("given")
    if page.sur_line is not None:
        cyr_s, lat_s = _split_bilingual(page.sur_line.text)
        page.cyr_surname, page.latin_surname = cyr_s, norm_latin_name(lat_s) or None
    if page.giv_line is not None:
        cyr_g, lat_g = _split_bilingual(page.giv_line.text)
        page.cyr_given, page.latin_given = cyr_g, norm_latin_name(lat_g) or None
    native = resolve_native_name(page, mrz_surname, mrz_given, engine, image)
    if native is not None:
        out[FieldId.NATIVE_NAME] = native

    # --- passport number printed top-right (second sighting for the MRZ number)
    num_line = value("number")
    if num_line is not None:
        page.doc_number = norm_doc_number(num_line.text) or None

    # --- issue date (cross-checked against MRZ expiry)
    issue_line = value("issue")
    if issue_line is not None:
        issued = parse_passport_date(issue_line.text, "issue", today, mrz_expiry)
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
    if auth_line is not None:
        code = norm_authority(_digits_if_four(auth_line.text))
        if code and auth_line.confidence >= _OCR_CONF_MIN:
            out[FieldId.AUTHORITY] = FieldValue(code, Confidence.HIGH, Source.DATA_PAGE)
        else:
            out[FieldId.AUTHORITY] = FieldValue(
                code or auth_line.text.strip(), Confidence.LOW, Source.DATA_PAGE
            )

    # --- place of birth (usually region/city + country code, Cyrillic)
    place_line = value("place")
    if place_line is not None:
        cyr, country = _split_bilingual(place_line.text)
        text = norm_cyrillic_place(cyr)
        code = re.sub(r"[^A-Z]", "", country.upper())
        if len(code) == 3:
            text = f"{text}/{code}"  # e.g. "М. ЧЕРКАСИ/UKR" — country code kept for comparison
        conf = Confidence.HIGH if place_line.confidence >= _OCR_CONF_MIN else Confidence.LOW
        out[FieldId.PLACE_OF_BIRTH] = FieldValue(text, conf, Source.DATA_PAGE)
    return page


def _same_latin(a: str | None, b: str | None) -> bool:
    """Latin names equal ignoring separators (MRZ shows hyphens as spaces)."""
    norm = lambda x: re.sub(r"[\s<\-]+", " ", (x or "").upper()).strip()  # noqa: E731
    return bool(norm(a)) and norm(a) == norm(b)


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
    from .normalize import fold_to_cyrillic

    s = fold_to_cyrillic(s)
    s = re.sub(r"[^А-ЯҐЄІЇЬ'.\- ]", "", s)
    return re.sub(r"\s+", " ", s).strip(" .")
