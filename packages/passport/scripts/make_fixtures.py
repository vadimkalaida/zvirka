"""Render synthetic DS-160 review-page screenshots for tests (fictional data only).

Usage (macOS, uses the system Verdana font like the DS-160 site):
    uv run python scripts/make_fixtures.py

Writes PNGs into tests/fixtures/; the two DS-160 specimen pages go into the bundled self-test
folder (src/passcheck/selftest/), which the tests read too. The rendered PNGs are committed, so
tests don't need fonts.
The "specimen" set matches the public-domain Ukrainian passport specimen
(tests/fixtures/ua_passport_specimen.jpg: TKACHENKO MARIANA, XX000000).
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FONT = "/System/Library/Fonts/Supplemental/Verdana.ttf"
OUT = Path(__file__).resolve().parent.parent / "tests" / "fixtures"
SELFTEST = Path(__file__).resolve().parent.parent / "src" / "passcheck" / "selftest"

LABEL_COLOR = (130, 130, 130)
VALUE_COLOR = (20, 20, 20)
BAND = (233, 237, 246)
WIDTH = 1500
LABEL_X, VALUE_X = 60, 730
LABEL_WRAP = 30  # chars per label line (mimics the narrow label column)


def wrap(text: str, width: int) -> list[str]:
    words, lines, cur = text.split(), [], ""
    for w in words:
        if len(cur) + len(w) + 1 > width and cur:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        lines.append(cur)
    return lines


def render(rows: list[tuple[str, str]], path: Path, title: str | None = None) -> None:
    font = ImageFont.truetype(FONT, 30)
    line_h = 38
    blocks = []
    for label, value in rows:
        llines = wrap(label + ":", LABEL_WRAP)
        vlines = wrap(value, 34)
        blocks.append((llines, vlines, max(len(llines), len(vlines)) * line_h + 26))
    height = sum(b[2] for b in blocks) + (90 if title else 30)
    img = Image.new("RGB", (WIDTH, height), "white")
    d = ImageDraw.Draw(img)
    y = 20
    if title:
        d.text((800, y), title, font=font, fill=(30, 40, 120))
        y += 70
    for llines, vlines, h in blocks:
        d.rectangle([LABEL_X - 8, y, WIDTH - 100, y + h - 8], fill=BAND)
        ly = y + (h - 8 - len(llines) * line_h) // 2
        for ln in llines:
            d.text((LABEL_X, ly), ln, font=font, fill=LABEL_COLOR)
            ly += line_h
        vy = y + (h - 8 - len(vlines) * line_h) // 2
        for vl in vlines:
            d.text((VALUE_X, vy), vl, font=font, fill=VALUE_COLOR)
            vy += line_h
        y += h
    img.save(path)
    print("wrote", path.relative_to(OUT.parent.parent))


SPECIMEN_PERSONAL = [
    ("Name Provided", "TKACHENKO, MARIANA"),
    ("Full Name in Native Alphabet", "ТКАЧЕНКО МАР'ЯНА"),
    ("Other Names Used", "NO"),
    ("Telecode Name Used", "NO"),
    ("Sex", "FEMALE"),
    ("Marital Status", "SINGLE"),
    ("Date of Birth", "24 AUGUST 1991"),
    ("Country/Region of Birth", "KYIV, KYIV REG, UKRAINE"),
    ("Country/Region of Origin (Nationality)", "UKRAINE"),
    (
        "Do you hold or have you held any nationality other than the one indicated above on "
        "nationality?",
        "NO",
    ),
    ("National Identification Number", "1234567890"),
    ("U.S. Social Security Number", "DOES NOT APPLY"),
]

SPECIMEN_PASSPORT = [
    ("Passport/Travel Document Type", "REGULAR"),
    ("Passport/Travel Document Number", "XX000000"),
    ("Passport Book Number", "DOES NOT APPLY"),
    ("Country/Authority that Issued Passport/Travel Document", "UKRAINE"),
    ("City where issued", "XXXX"),
    ("Country/Region where issued", "UKRAINE"),
    ("Issuance Date", "25 SEPTEMBER 2013"),
    ("Expiration Date", "25 SEPTEMBER 2023"),
    ("Have you ever lost a passport or had one stolen?", "NO"),
]


def td1_lines(state, number, birth, sex, expiry, nationality, surname, given) -> list[str]:
    import sys

    sys.path.insert(0, str(OUT.parent.parent / "src"))
    from passcheck.mrz import check_digit

    l1 = f"ID{state}{number}{check_digit(number)}".ljust(30, "<")
    l2_core = f"{birth}{check_digit(birth)}{sex}{expiry}{check_digit(expiry)}{nationality}"
    l2_core = l2_core.ljust(29, "<")
    composite = check_digit(l1[5:30] + l2_core[0:7] + l2_core[8:15] + l2_core[18:29])
    l2 = l2_core + str(composite)
    l3 = f"{surname}<<{given.replace(' ', '<')}".ljust(30, "<")
    return [l1, l2, l3]


def render_id_card(path: Path) -> None:
    """Fictional Polish-style ID card (TD1) with a valid 3-line MRZ."""
    mono = ImageFont.truetype("/System/Library/Fonts/Supplemental/Courier New Bold.ttf", 46)
    font = ImageFont.truetype(FONT, 26)
    img = Image.new("RGB", (1000, 640), (236, 232, 240))
    d = ImageDraw.Draw(img)
    d.text((300, 30), "RZECZPOSPOLITA POLSKA", font=font, fill=(60, 30, 60))
    d.text((300, 70), "DOWÓD OSOBISTY / IDENTITY CARD", font=font, fill=(60, 30, 60))
    d.rectangle([40, 120, 260, 400], fill=(200, 200, 205))
    rows = [("NAZWISKO / SURNAME", "KOWALSKA"), ("IMIONA / GIVEN NAMES", "ANNA"),
            ("DATA URODZENIA / DATE OF BIRTH", "12.03.1990")]  # fmt: skip
    y = 130
    for label, value in rows:
        d.text((300, y), label, font=ImageFont.truetype(FONT, 18), fill=(110, 90, 110))
        d.text((300, y + 24), value, font=font, fill=(20, 20, 20))
        y += 80
    lines = td1_lines("POL", "ABC523456", "900312", "F", "330101", "POL", "KOWALSKA", "ANNA")
    y = 440
    for line in lines:
        d.text((40, y), line, font=mono, fill=(10, 10, 10))
        y += 58
    img.save(path)
    print("wrote", path.relative_to(OUT.parent.parent), lines)


def main() -> None:
    render_id_card(OUT / "pol_id_card_synthetic.png")
    render(SPECIMEN_PERSONAL, SELFTEST / "ds160_specimen_personal.png")
    render(
        SPECIMEN_PASSPORT,
        SELFTEST / "ds160_specimen_passport.png",
        title="Edit Passport/Travel Document Information",
    )
    (OUT / "ds160_specimen_paste.txt").write_text(
        "\n".join(f"{label}:\t{value}" for label, value in SPECIMEN_PERSONAL + SPECIMEN_PASSPORT)
        + "\n",
        encoding="utf-8",
    )
    print("wrote tests/fixtures/ds160_specimen_paste.txt")


if __name__ == "__main__":
    main()
