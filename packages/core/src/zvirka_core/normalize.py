"""Format normalization: make "same information, different format" comparable.

Rule: normalize *formats*, never *content*. After normalization, comparison is exact (R10).
Every parser returns None for unparseable input rather than guessing.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date

# ---------------------------------------------------------------- dates

EN_MONTHS = {
    "JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "JUN": 6,
    "JUL": 7, "AUG": 8, "SEP": 9, "OCT": 10, "NOV": 11, "DEC": 12,
}  # fmt: skip
EN_MONTHS_FULL = {
    "JANUARY": 1, "FEBRUARY": 2, "MARCH": 3, "APRIL": 4, "MAY": 5, "JUNE": 6, "JULY": 7,
    "AUGUST": 8, "SEPTEMBER": 9, "OCTOBER": 10, "NOVEMBER": 11, "DECEMBER": 12,
}  # fmt: skip
UA_MONTHS = {
    "СІЧ": 1, "ЛЮТ": 2, "БЕР": 3, "КВІ": 4, "ТРА": 5, "ЧЕР": 6,
    "ЛИП": 7, "СЕР": 8, "ВЕР": 9, "ЖОВ": 10, "ЛИС": 11, "ГРУ": 12,
}  # fmt: skip

_DS160_DATE = re.compile(r"^\s*(\d{1,2})\s+([A-Z]+)\s+(\d{4})\s*$")


def parse_ds160_date(text: str) -> date | None:
    """`17 MAY 1988` (DS-160 review page). Also accepts 3-letter months."""
    m = _DS160_DATE.match(fold_to_latin(text).upper())
    if not m:
        return None
    day, mon, year = int(m.group(1)), m.group(2), int(m.group(3))
    month = EN_MONTHS_FULL.get(mon) or EN_MONTHS.get(mon)
    return _safe_date(year, month, day)


def resolve_two_digit_year(
    yy: int, kind: str, today: date | None = None, expiry: date | None = None
) -> int:
    """Century for a 2-digit year. kind: 'birth' | 'issue' | 'expiry'."""
    today = today or date.today()
    if kind == "expiry":
        return 2000 + yy
    candidate = 2000 + yy
    if candidate > today.year:
        candidate -= 100
    if kind == "issue" and expiry is not None and candidate < expiry.year - 15:
        candidate += 100
    return candidate


def parse_mrz_date(yymmdd: str, kind: str, today: date | None = None) -> date | None:
    if not re.fullmatch(r"\d{6}", yymmdd or ""):
        return None
    yy, mm, dd = int(yymmdd[:2]), int(yymmdd[2:4]), int(yymmdd[4:])
    return _safe_date(resolve_two_digit_year(yy, kind, today), mm, dd)


def parse_passport_date(
    text: str, kind: str, today: date | None = None, expiry: date | None = None
) -> date | None:
    """Data-page dates: `25 ВЕР/SEP 13`, `24 СЕР/AUG 91`, `25 BEP/SEP13`, `13 MAR 2026`.

    Positional, so OCR noise inside the month (`СІЧ` read as `CI4`) cannot shift the fields:
    day = first number, month = the Latin abbreviation (else the Ukrainian one), year = last
    number. Returns None unless all three are found.
    """
    text = (text or "").strip()
    # Year is always digits: repair O/О read in its place (`19 ЖОВ/ОСТ О0`).
    text = text[:-4] + text[-4:].translate(str.maketrans("OoОо", "0000"))
    day_m = re.match(r"\D{0,2}?(\d{1,2})(?!\d)", text)
    year_m = re.search(r"(?<!\d)(\d{4}|\d{2})\D{0,2}$", text)
    if not day_m or not year_m or year_m.start() <= day_m.end():
        return None
    month = _month_from_token(text[day_m.end() : year_m.start()])
    if month is None:
        return None
    ytxt = year_m.group(1)
    year = int(ytxt) if len(ytxt) == 4 else resolve_two_digit_year(int(ytxt), kind, today, expiry)
    return _safe_date(year, month, int(day_m.group(1)))


def _month_from_token(token: str) -> int | None:
    parts = [p.strip() for p in token.split("/") if p.strip()]
    # Latin half first: the recognizer reads it more reliably than the Cyrillic half.
    for part in reversed(parts):
        latin = re.sub(r"[^A-Z]", "", fold_to_latin(part).upper())[:3]
        if latin in EN_MONTHS:
            return EN_MONTHS[latin]
    for part in parts:
        cyr = re.sub(r"[^А-ЯІЇЄҐ]", "", fold_to_cyrillic(part).upper())[:3]
        if cyr in UA_MONTHS:
            return UA_MONTHS[cyr]
    return None


def _safe_date(year: int | None, month: int | None, day: int | None) -> date | None:
    if not (year and month and day):
        return None
    try:
        return date(year, month, day)
    except ValueError:
        return None


def format_date(d: date) -> str:
    return f"{d.day:02d}.{d.month:02d}.{d.year}"


# ---------------------------------------------------------------- scripts & homoglyphs

APOSTROPHES = "'’ʼ‘`´′"

# Visually identical capital letters (OCR on mixed-script lines swaps them freely).
_LAT_TO_CYR = {
    "A": "А", "B": "В", "C": "С", "E": "Е", "H": "Н", "I": "І", "K": "К", "M": "М",
    "O": "О", "P": "Р", "T": "Т", "X": "Х", "Y": "У",
}  # fmt: skip
_CYR_TO_LAT = {v: k for k, v in _LAT_TO_CYR.items()}
# Cyrillic glyphs the recognizer emits that don't exist in Ukrainian, or digits inside words.
_CYR_EXTRA = {"Ё": "Е", "Ы": "И", "Э": "Е", "Ъ": "Ь", "4": "Ч", "3": "З", "0": "О", "6": "Б",
              "F": "Г"}  # fmt: skip


def _unify_apostrophes(s: str) -> str:
    return "".join("'" if ch in APOSTROPHES else ch for ch in s)


def _clean(s: str) -> str:
    s = unicodedata.normalize("NFC", s or "")
    s = _unify_apostrophes(s).upper()
    return re.sub(r"\s+", " ", s).strip(" ,.;:")


def fold_to_cyrillic(s: str) -> str:
    """For Cyrillic-only fields: map Latin look-alikes and impossible glyphs to Ukrainian."""
    s = _clean(s)
    out = []
    for ch in s:
        ch = _LAT_TO_CYR.get(ch, ch)
        out.append(_CYR_EXTRA.get(ch, ch))
    return "".join(out)


# Cyrillic glyphs the recognizer emits inside Latin words with no exact twin above (measured:
# "ДОRОSНЕNКО"-style readings of a printed Latin name starting with D).
_LAT_EXTRA = {"Д": "D"}


def fold_to_latin(s: str) -> str:
    """For fields that must be Latin: map Cyrillic look-alikes to Latin."""
    return "".join(_CYR_TO_LAT.get(ch) or _LAT_EXTRA.get(ch, ch) for ch in _clean(s))


# ---------------------------------------------------------------- names


def norm_cyrillic_name(s: str) -> str:
    """Comparable form of a Cyrillic full name: folded letters, single spaces, `'` apostrophe."""
    s = fold_to_cyrillic(s)
    s = re.sub(r"[^А-ЯҐЄІЇЬ' \-]", "", s)
    return re.sub(r"\s+", " ", s).strip()


def norm_latin_name(s: str) -> str:
    s = fold_to_latin(s)
    s = re.sub(r"[^A-Z' \-]", "", s)
    return re.sub(r"\s+", " ", s).strip()


def to_mrz_name(s: str) -> str:
    """Latin name as it would appear in the MRZ: separators become `<`, apostrophes vanish."""
    s = norm_latin_name(s).replace("'", "")
    return re.sub(r"[ \-]+", "<", s)


def split_ds160_name(name_provided: str) -> tuple[str, str]:
    """`SYDORENKO, TETIANA` -> (`SYDORENKO`, `TETIANA`)."""
    surname, _, given = name_provided.partition(",")
    return norm_latin_name(surname), norm_latin_name(given)


# Official Ukrainian transliteration (Cabinet of Ministers resolution No. 55, 2010).
_UA_TRANSLIT = {
    "А": "A", "Б": "B", "В": "V", "Г": "H", "Ґ": "G", "Д": "D", "Е": "E", "Є": ("YE", "IE"),
    "Ж": "ZH", "З": "Z", "И": "Y", "І": "I", "Ї": ("YI", "I"), "Й": ("Y", "I"), "К": "K",
    "Л": "L", "М": "M", "Н": "N", "О": "O", "П": "P", "Р": "R", "С": "S", "Т": "T", "У": "U",
    "Ф": "F", "Х": "KH", "Ц": "TS", "Ч": "CH", "Ш": "SH", "Щ": "SHCH", "Ь": "",
    "Ю": ("YU", "IU"), "Я": ("YA", "IA"), "'": "", "-": "-", " ": " ",
}  # fmt: skip


def transliterate_ua(s: str) -> str:
    """Cyrillic -> Latin per the official Ukrainian passport table (ЗГ -> ZGH)."""
    s = norm_cyrillic_name(s)
    out = []
    word_start = True
    for i, ch in enumerate(s):
        rule = _UA_TRANSLIT.get(ch)
        if rule is None:
            return ""  # character we can't transliterate -> no reliable result
        if isinstance(rule, tuple):
            out.append(rule[0] if word_start else rule[1])
        elif ch == "Г" and i > 0 and s[i - 1] == "З":
            out.append("GH")
        else:
            out.append(rule)
        word_start = ch in " -"
    return "".join(out)


# ---------------------------------------------------------------- sex

_SEX = {"F": "F", "FEMALE": "F", "Ж": "F", "M": "M", "MALE": "M", "Ч": "M", "X": "X", "<": "X"}


def norm_sex(s: str) -> str | None:
    s = _clean(s)
    if "/" in s:  # data page: `Ж/F`
        s = s.split("/")[-1].strip()
    if s in _SEX:
        return _SEX[s]
    if (latin := fold_to_latin(s)) in _SEX:
        return _SEX[latin]
    word = fold_to_cyrillic(s)  # Ukrainian words: "жіноча", "Жін.", "чоловіча", "чол."
    if word.startswith(("ЖІН", "ЖИН", "ЖЕН")):
        return "F"
    if word.startswith("ЧОЛ"):
        return "M"
    return None


# ---------------------------------------------------------------- simple field forms


def norm_doc_number(s: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", fold_to_latin(s))


def norm_authority(s: str) -> str | None:
    digits = re.sub(r"\s", "", s or "")
    return digits if re.fullmatch(r"\d{4}", digits) else None


# Cyrillic letters the recognizer confuses, restricted to pairs that the official
# transliteration tells apart (so the MRZ Latin name can decide which one is right).
_CYR_CONFUSIONS = {
    "Є": "СЕ", "С": "Є", "Е": "Є", "Ю": "ІО", "І": "ЮИ", "О": "Ю", "И": "І", "Й": "И",
    "Я": "А", "А": "Я", "Ш": "Щ", "Щ": "Ш", "Г": "ҐФ", "Ґ": "Г", "Ф": "Г",
}  # fmt: skip


def correct_cyrillic_by_latin(cyrillic: str, latin: str, max_edits: int = 2) -> str | None:
    """Fix OCR confusions in a Cyrillic name using its (trusted) Latin form.

    Tries up to `max_edits` substitutions from _CYR_CONFUSIONS; returns the corrected name only
    if exactly ONE candidate transliterates to `latin`. Otherwise None (no guessing).
    """
    base = norm_cyrillic_name(cyrillic)
    target = re.sub(r"[\s<\-]+", " ", latin.strip().upper())

    def fits(cand: str) -> bool:
        return transliterate_ua(cand).replace("-", " ") == target

    if not base or not target:
        return None
    if fits(base):
        return base
    positions = [i for i, ch in enumerate(base) if ch in _CYR_CONFUSIONS]
    found: set[str] = set()
    frontier = {base}
    for _ in range(max_edits):
        nxt = set()
        for cand in frontier:
            for i in positions:
                for repl in _CYR_CONFUSIONS.get(cand[i], ""):
                    variant = cand[:i] + repl + cand[i + 1 :]
                    if fits(variant):
                        found.add(variant)
                    nxt.add(variant)
        if found:
            break
        frontier = nxt
    return found.pop() if len(found) == 1 else None
