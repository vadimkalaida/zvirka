"""Machine Readable Zone (ICAO 9303): locate in OCR output, repair, parse, validate check digits.

Supports TD3 (2x44, passports), TD2 (2x36) and TD1 (3x30, ID cards).
A field whose check digit fails after repair gets Confidence.FAILED and can never be a match.
"""

from __future__ import annotations

import itertools
import re
from dataclasses import dataclass, field
from datetime import date

import cv2

from zvirka_core.countries import display_name
from zvirka_core.imaging import crop_box
from zvirka_core.normalize import format_date, parse_mrz_date

from .models import Confidence, FieldId, FieldValue, Source

FORMATS = {"TD3": (2, 44), "TD2": (2, 36), "TD1": (3, 30)}

_TO_DIGIT = str.maketrans({"O": "0", "Q": "0", "D": "0", "U": "0", "I": "1", "L": "1",
                           "Z": "2", "S": "5", "B": "8", "G": "6", "T": "7"})  # fmt: skip
_TO_ALPHA = str.maketrans({"0": "O", "1": "I", "2": "Z", "5": "S", "8": "B", "6": "G", "4": "A"})


def check_digit(s: str) -> int:
    total = 0
    for i, ch in enumerate(s):
        if ch.isdigit():
            v = int(ch)
        elif "A" <= ch <= "Z":
            v = ord(ch) - 55
        else:  # '<' and anything unexpected
            v = 0
        total += v * (7, 3, 1)[i % 3]
    return total % 10


def _cd_core(data: str, cd: str) -> bool:
    """Check digit of a field that must not be empty (empty fields pass _cd_ok trivially)."""
    return data.strip("<") != "" and _cd_ok(data, cd)


def _cd_ok(data: str, cd: str) -> bool:
    if cd == "<":
        return data.strip("<") == "" or check_digit(data) == 0
    return cd.isdigit() and check_digit(data) == int(cd)


# ------------------------------------------------------------------ text cleanup / location

_FILLER_LOOKALIKES = str.maketrans({"‹": "<", "(": "<", "{": "<", "[": "<", "く": "<",
                                     "≤": "<", "＜": "<"})  # fmt: skip


def clean_mrz_text(text: str) -> str:
    s = text.upper().replace("«", "<<").translate(_FILLER_LOOKALIKES)
    # Cyrillic look-alikes the East Slavic recognizer can emit inside an MRZ line.
    s = s.translate(str.maketrans("АВЕКМНОРСТХУІ", "ABEKMHOPCTXYI"))
    return re.sub(r"[^A-Z0-9<]", "", s)


def is_mrz_candidate(text: str) -> bool:
    raw = re.sub(r"\s", "", text)
    if len(raw) < 20:
        return False
    cleaned = clean_mrz_text(raw)
    if len(cleaned) / len(raw) < 0.9:
        return False
    # Real MRZ lines contain '<' fillers; a long all-digit line is allowed only at full length.
    # (A data-page row like "24 СЕР/AUG 91 1234567890" must never pass as an MRZ line.)
    if "<" in cleaned:
        return True
    return len(cleaned) >= 40 and sum(c.isdigit() for c in cleaned) > len(cleaned) * 0.4


@dataclass
class MrzCandidate:
    lines: list[str]
    boxes: list[tuple[float, float, float, float]]


def find_mrz_lines(ocr_lines) -> MrzCandidate | None:
    """Group OCR lines into rows, keep MRZ-looking rows, pick the bottom-most 2 or 3 of them."""
    rows: list[list] = []
    for ln in sorted(ocr_lines, key=lambda x: x.cy):
        if rows and abs(ln.cy - rows[-1][0].cy) < 0.5 * min(ln.height, rows[-1][0].height):
            rows[-1].append(ln)
        else:
            rows.append([ln])
    cands = []
    for row in rows:
        row = sorted(row, key=lambda x: x.x0)
        joined = "".join(x.text for x in row)
        if is_mrz_candidate(joined):
            box = (min(x.x0 for x in row), min(x.y0 for x in row),
                   max(x.x1 for x in row), max(x.y1 for x in row))  # fmt: skip
            cands.append((clean_mrz_text(joined), box))
    if len(cands) < 2:
        return None
    # Line 1 of every MRZ starts with the document type (P, I, A, C or V). Choose the last such
    # start that has enough lines after it; never pair unrelated rows (e.g. a date row + MRZ
    # line 1 when line 2 was not detected — the band re-read handles that case).
    for i in range(len(cands) - 1, -1, -1):
        doc_type = cands[i][0][:1].translate(_TO_ALPHA)  # "10HRV..." is "IOHRV..." misread
        if doc_type not in ("P", "I", "A", "C", "V") or len(cands[i][0]) < 2:
            continue
        trio = cands[i : i + 3]
        if len(trio) == 3 and doc_type in "IAC" and all(24 <= len(c[0]) <= 34 for c in trio):
            chosen = trio
        elif i + 1 < len(cands):
            chosen = cands[i : i + 2]
        else:
            continue
        return MrzCandidate([c[0] for c in chosen], [c[1] for c in chosen])
    return None


def guess_format(lines: list[str]) -> str | None:
    if len(lines) == 3:
        return "TD1"
    if len(lines) == 2:
        avg = sum(len(x) for x in lines) / 2
        if avg >= 40 or max(len(x) for x in lines) >= 41:
            return "TD3"
        if avg >= 33:
            return "TD2"
    return None


# ------------------------------------------------------------------ parsing


@dataclass
class MrzResult:
    doc_format: str
    lines: list[str]
    doc_type: str
    issuing_state: str
    surname: str
    given_names: str
    doc_number: str
    nationality: str
    birth_date: date | None
    sex: str
    expiry_date: date | None
    checks: dict[str, bool] = field(default_factory=dict)
    name_truncated: bool = False
    sex_guessed: bool = False  # sex letter was a look-alike (E read for F): likely, not certain

    @property
    def valid_count(self) -> int:
        return sum(self.checks.values())

    @property
    def core_valid(self) -> int:
        """Valid check digits on the fields that matter (number, birth, expiry). Unlike
        valid_count this ignores empty-field digits, which pass trivially even for garbage."""
        return sum(self.checks.get(k, False) for k in ("doc_number", "birth_date", "expiry_date"))

    @property
    def plausible(self) -> bool:
        return self.core_valid >= 2

    @property
    def all_valid(self) -> bool:
        return bool(self.checks) and all(self.checks.values())


def _digits(s: str) -> str:
    return s.translate(_TO_DIGIT)


def _alpha(s: str) -> str:
    return s.translate(_TO_ALPHA)


def _fit(line: str, n: int) -> list[str]:
    """Variants of `line` with exactly n chars: trim/pad trailing fillers, or adjust inner runs."""
    if len(line) == n:
        return [line]
    variants = []
    diff = n - len(line)
    runs = [(m.start(), m.end()) for m in re.finditer(r"<+", line)]
    if diff > 0:
        variants.append(line + "<" * diff)
        for start, _end in runs:
            variants.append(line[:start] + "<" * diff + line[start:])
    else:
        drop = -diff
        if line.endswith("<" * drop):
            variants.append(line[:n])
        for start, end in runs:
            if end - start >= drop:
                variants.append(line[:start] + line[start + drop :])
        variants.append(line[:n])
    seen, out = set(), []
    for v in variants:
        if len(v) == n and v not in seen:
            seen.add(v)
            out.append(v)
    return out


def _names(field_text: str) -> tuple[str, str, bool]:
    truncated = not field_text.endswith("<")
    text = _alpha(field_text)
    surname, _, given = text.partition("<<")
    surname = surname.replace("<", " ").strip()
    given = re.sub(r"<+", " ", given).strip()
    return surname, given, truncated


# Known document-number layouts: "A" = letter position, "9" = digit position.
_NUMBER_LAYOUTS = {("UKR", "TD3"): "AA999999<"}


def _repair_doc_number(number: str, state: str, fmt: str) -> str:
    """Positional letter/digit repair, ONLY for document types whose number layout is known.

    Generic look-alike guessing is deliberately not done: the composite check digit gives the
    document number exactly the same weights as its own check digit, so it cannot independently
    confirm a guessed swap (measured ~12% false acceptance when tried). Unknown layouts keep the
    raw reading and rely on the check digit plus a second sighting (see passport.py).
    """
    layout = _NUMBER_LAYOUTS.get((state, fmt))
    if not layout or len(number) != len(layout):
        return number
    out = []
    for ch, kind in zip(number, layout, strict=True):
        if kind == "A":
            out.append(ch.translate(_TO_ALPHA))
        elif kind == "9":
            out.append(ch.translate(_TO_DIGIT))
        else:
            out.append(ch)
    return "".join(out)


def parse_lines(lines: list[str], doc_format: str, today: date | None = None) -> MrzResult | None:
    count, width = FORMATS[doc_format]
    if len(lines) != count:
        return None
    best: MrzResult | None = None
    for fitted in itertools.product(*[_fit(x, width) for x in lines]):
        res = _parse_fitted(list(fitted), doc_format, today)
        if res and (best is None or res.valid_count > best.valid_count):
            best = res
            if res.all_valid:
                break
    return best


_SEX_LOOKALIKES = {"E": "F", "P": "F", "H": "M", "N": "M"}


def _parse_fitted(lines: list[str], fmt: str, today: date | None) -> MrzResult:
    if fmt in ("TD3", "TD2"):
        l1, l2 = lines
        w = FORMATS[fmt][1]
        doc_type, state = l1[0:2], _alpha(l1[2:5])
        surname, given, truncated = _names(l1[5:w])
        number, num_cd = l2[0:9], _digits(l2[9])
        nationality = _alpha(l2[10:13])
        dob, dob_cd = _digits(l2[13:19]), _digits(l2[19])
        sex = l2[20]
        exp, exp_cd = _digits(l2[21:27]), _digits(l2[27])
        if fmt == "TD3":
            opt, opt_cd, comp = l2[28:42], _digits(l2[42]), _digits(l2[43])
        else:
            opt, opt_cd, comp = l2[28:35], None, _digits(l2[35])

        def composite_ok(num: str) -> bool:
            if fmt == "TD3":
                data = num + num_cd + dob + dob_cd + exp + exp_cd + opt + opt_cd
            else:
                data = num + num_cd + dob + dob_cd + exp + exp_cd + opt
            return _cd_ok(data, comp)

        number = _repair_doc_number(number, state, fmt)
        checks = {
            "doc_number": _cd_core(number, num_cd),
            "birth_date": _cd_core(dob, dob_cd),
            "expiry_date": _cd_core(exp, exp_cd),
            "composite": composite_ok(number),
        }
        if fmt == "TD3":
            checks["optional"] = _cd_ok(opt, opt_cd)
    else:  # TD1
        l1, l2, l3 = lines
        doc_type, state = l1[0:2], _alpha(l1[2:5])
        number, num_cd, opt1 = l1[5:14], _digits(l1[14]), l1[15:30]
        dob, dob_cd = _digits(l2[0:6]), _digits(l2[6])
        sex = l2[7]
        exp, exp_cd = _digits(l2[8:14]), _digits(l2[14])
        nationality, opt2, comp = _alpha(l2[15:18]), l2[18:29], _digits(l2[29])
        surname, given, truncated = _names(l3[0:30])

        def composite_ok(num: str) -> bool:
            data = num + num_cd + opt1 + dob + dob_cd + exp + exp_cd + opt2
            return _cd_ok(data, comp)

        number = _repair_doc_number(number, state, fmt)
        checks = {
            "doc_number": _cd_core(number, num_cd),
            "birth_date": _cd_core(dob, dob_cd),
            "expiry_date": _cd_core(exp, exp_cd),
            "composite": composite_ok(number),
        }

    sex = {"0": "<"}.get(sex, sex)
    # Only M, F or < can stand here and no check digit protects it. OCR often drops the bottom
    # stroke of F (-> E) on blurry photos; such a letter is a likely reading, never a certain one.
    sex_guessed = sex not in "MF<" and sex in _SEX_LOOKALIKES
    sex = _SEX_LOOKALIKES.get(sex, sex)
    return MrzResult(
        doc_format=fmt,
        lines=lines,
        doc_type=doc_type.replace("<", ""),
        issuing_state=state.replace("<", ""),
        surname=surname,
        given_names=given,
        doc_number=number.replace("<", ""),
        nationality=nationality.replace("<", ""),
        birth_date=parse_mrz_date(dob, "birth", today),
        sex=sex if len(sex) == 1 and sex in "MF<" else "?",
        expiry_date=parse_mrz_date(exp, "expiry", today),
        checks=checks,
        name_truncated=truncated,
        sex_guessed=sex_guessed,
    )


def parse_candidate(lines: list[str], today: date | None = None) -> MrzResult | None:
    """Parse 2- or 3-line MRZ text. For 2 lines, TD3 and TD2 are both tried and the parse with
    more valid check digits wins (OCR often drops trailing '<' fillers, so line length alone
    can make a passport look like a TD2 document)."""
    fmt = guess_format(lines)
    if fmt is None:
        return None
    if fmt == "TD1":
        return parse_lines(lines, fmt, today)
    options = [r for f in ("TD3", "TD2") if (r := parse_lines(lines, f, today)) is not None]
    if not options:
        return None
    preferred = {"TD3": 0, "TD2": 1} if fmt == "TD3" else {"TD2": 0, "TD3": 1}
    return max(
        options,
        key=lambda r: (
            r.all_valid,
            r.valid_count / max(1, len(r.checks)),
            -preferred[r.doc_format],
        ),
    )


# ------------------------------------------------------------------ image -> MRZ


@dataclass
class MrzReading:
    result: MrzResult
    recognizers_agree_on_names: bool
    recognizers_agree_on_number: bool


def read_mrz(engine, image, ocr_lines, today: date | None = None) -> MrzReading | None:
    """Locate and parse the MRZ; read it with both recognizers and keep the better parse.

    Falls back to re-reading an upscaled bottom band when the full-page pass finds nothing usable.
    """
    reading = _read_from_lines(engine, image, ocr_lines, today)
    if reading and reading.result.plausible:
        return reading
    h = image.shape[0]
    band = image[int(h * 0.55) :, :]
    band = cv2.resize(band, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    band_reading = _read_from_lines(engine, band, engine.read(band, "eslav"), today)

    def score(r):
        return (r.result.core_valid, r.result.valid_count) if r else (-1, -1)

    best = band_reading if score(band_reading) > score(reading) else reading
    # No valid check digit on number/birth/expiry at all: this is not an MRZ we can use.
    return best if best is not None and best.result.core_valid >= 1 else None


def _read_from_lines(engine, image, ocr_lines, today) -> MrzReading | None:
    cand = find_mrz_lines(ocr_lines)
    if cand is None:
        return None
    primary = parse_candidate(cand.lines, today)
    crops = [crop_box(image, b, pad=0.3) for b in cand.boxes]
    alt_lines = [clean_mrz_text(text) for text, _ in engine.recognize(crops, "en")]
    alt = parse_candidate(alt_lines, today)
    options = [r for r in (primary, alt) if r is not None]
    if not options:
        return None
    best = max(options, key=lambda r: r.valid_count)  # ties keep primary (eslav)
    both = primary is not None and alt is not None
    names_agree = both and (primary.surname, primary.given_names) == (alt.surname, alt.given_names)
    number_agree = both and primary.doc_number == alt.doc_number
    return MrzReading(best, names_agree, number_agree)


# ------------------------------------------------------------------ to passport fields


def to_fields(
    res: MrzResult, names_confirmed: bool, number_confirmed: bool
) -> dict[FieldId, FieldValue]:
    """Convert a parsed MRZ into passport fields with per-field confidence.

    *_confirmed: an independent second sighting (other recognizer, or printed on the page).
    Names have no check digit; the document number's check digit is blind to some OCR swaps
    (1/L, 0/U, 6/G), so both need a second sighting to be HIGH.
    """
    composite = res.checks.get("composite", False)

    def by_check(name: str) -> Confidence:
        if not res.checks.get(name, False):
            return Confidence.FAILED
        return Confidence.HIGH if composite else Confidence.LOW

    names_conf = Confidence.HIGH if names_confirmed else Confidence.LOW
    number_conf = by_check("doc_number")
    if number_conf is Confidence.HIGH and not number_confirmed:
        number_conf = Confidence.LOW
    out: dict[FieldId, FieldValue] = {
        FieldId.SURNAME: FieldValue(res.surname, names_conf, Source.MRZ),
        FieldId.GIVEN_NAMES: FieldValue(res.given_names, names_conf, Source.MRZ),
        FieldId.DOC_NUMBER: FieldValue(res.doc_number, number_conf, Source.MRZ),
    }
    if res.birth_date:
        out[FieldId.BIRTH_DATE] = FieldValue(
            format_date(res.birth_date), by_check("birth_date"), Source.MRZ
        )
    else:
        out[FieldId.BIRTH_DATE] = FieldValue("?", Confidence.FAILED, Source.MRZ)
    if res.expiry_date:
        out[FieldId.EXPIRY_DATE] = FieldValue(
            format_date(res.expiry_date), by_check("expiry_date"), Source.MRZ
        )
    else:
        out[FieldId.EXPIRY_DATE] = FieldValue("?", Confidence.FAILED, Source.MRZ)
    sex_conf = (
        Confidence.HIGH if res.sex in ("M", "F", "<") and not res.sex_guessed else Confidence.LOW
    )
    out[FieldId.SEX] = FieldValue(res.sex if res.sex != "<" else "X", sex_conf, Source.MRZ)
    for fid, code in ((FieldId.NATIONALITY, res.nationality),
                      (FieldId.ISSUING_COUNTRY, res.issuing_state)):  # fmt: skip
        known = display_name(code) != code or code in ("D",)
        out[fid] = FieldValue(code, Confidence.HIGH if known else Confidence.LOW, Source.MRZ)
    return out
