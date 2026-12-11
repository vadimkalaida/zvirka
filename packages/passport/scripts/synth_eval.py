"""Synthetic Ukrainian passports -> end-to-end accuracy evaluation.

Builds fictional passports on the public-domain specimen template (values erased and re-printed,
MRZ regenerated with valid check digits), damages them like phone photos, pairs each with a
DS-160 (half of them with ONE planted error), runs the real pipeline and reports:

  * missed errors   : planted error shown as MATCH   (must be 0)
  * caught          : planted error shown as MISMATCH
  * flagged         : planted error shown as CHECK   (acceptable: the user looks)
  * false alarms    : correct field shown as MISMATCH (should be rare)
  * extra checks    : correct field shown as CHECK

Usage (macOS fonts):  uv run python scripts/synth_eval.py [N] [--seed S] [--save DIR]
"""

from __future__ import annotations

import argparse
import random
import sys
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from passcheck.compare import compare  # noqa: E402
from passcheck.ds160 import extract_from_text  # noqa: E402
from passcheck.models import FieldId, Status  # noqa: E402
from passcheck.mrz import check_digit  # noqa: E402
from passcheck.passport import read_passport  # noqa: E402
from zvirka_core.normalize import transliterate_ua  # noqa: E402
from zvirka_core.ocr.engine import OcrEngine  # noqa: E402
from zvirka_core.places import REGIONS, _gazetteer  # noqa: E402

TEMPLATE = ROOT.parent / "core" / "tests" / "fixtures" / "ua_passport_specimen.jpg"
FONT = "/System/Library/Fonts/Supplemental/Arial.ttf"
MONO = "/System/Library/Fonts/Supplemental/Courier New Bold.ttf"

SURNAMES = ["ШЕВЧЕНКО", "КОВАЛЕНКО", "БОНДАРЕНКО", "ТКАЧУК", "КРАВЧЕНКО", "ОЛІЙНИК", "ЩЕРБАК",
            "ЗГУРСЬКИЙ", "ЯРЕМЧУК", "ЄВТУШЕНКО", "ПІДДУБНИЙ", "ДЬЯЧЕНКО", "КОЗАЧЕНКО",
            "МАР'ЯНЕНКО", "П'ЯТНИЦЯ", "КОВАЛЬ-ШЕВЧУК", "ЮЩЕНКО", "ЇЖАКЕВИЧ", "ЛИСЕНКО", "МЕЛЬНИК",
            "ГОНЧАРУК", "ФЕДОРЕНКО", "ЖУРАВЕЛЬ", "ЦИБУЛЬСЬКИЙ"]  # fmt: skip
GIVEN_F = ["МАР'ЯНА", "ЮЛІЯ", "НАТАЛІЯ", "ОЛЕНА", "ІРИНА", "ТЕТЯНА", "ВАЛЕНТИНА", "ЛЮДМИЛА",
           "ГАННА", "ЯРОСЛАВА", "ЄВГЕНІЯ", "ОКСАНА", "СОФІЯ", "ХРИСТИНА"]  # fmt: skip
GIVEN_M = ["ОЛЕКСАНДР", "ЄВГЕН", "ЯРОСЛАВ", "ДМИТРО", "АНДРІЙ", "СЕРГІЙ", "ЙОСИП", "ЮРІЙ",
           "ВОЛОДИМИР", "МИКОЛА", "ВІТАЛІЙ", "ОЛЕКСІЙ", "ГРИГОРІЙ", "ЩАСЛАВ"]  # fmt: skip
UA_MON = ["СІЧ", "ЛЮТ", "БЕР", "КВІ", "ТРА", "ЧЕР", "ЛИП", "СЕР", "ВЕР", "ЖОВ", "ЛИС", "ГРУ"]
EN_MON = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
EN_FULL = ["JANUARY", "FEBRUARY", "MARCH", "APRIL", "MAY", "JUNE", "JULY", "AUGUST", "SEPTEMBER",
           "OCTOBER", "NOVEMBER", "DECEMBER"]  # fmt: skip


# ------------------------------------------------------------------ fictional person


@dataclass
class Person:
    surname: str
    given: str
    sex: str
    birth: date
    issue: date
    expiry: date
    number: str
    authority: str
    place_passport: str  # Cyrillic as printed
    place_ds160: str
    record: str


def _cities():
    by_name, _ = _gazetteer()
    return [(n, p.region) for n, ps in by_name.items() for p in ps
            if p.category == "М" and "'" not in n and " " not in n]  # fmt: skip


def make_person(rng: random.Random, cities) -> Person:
    sex = rng.choice("FM")
    birth = date(1950, 1, 1) + timedelta(days=rng.randrange(365 * 58))
    issue = date(2016, 1, 1) + timedelta(days=rng.randrange(365 * 9))
    if issue.month == 2 and issue.day == 29:
        issue = issue.replace(day=28)
    city, region = rng.choice(cities)
    reg_en = REGIONS[region].english[0] if region in REGIONS else "KYIV"
    if rng.random() < 0.3 and region not in ("KYIV_CITY", "SEVASTOPOL_CITY"):
        adj = REGIONS[region].adjective
        place_pp = "АР КРИМ/UKR" if region == "CRIMEA" else f"{adj} ОБЛ./UKR"
    else:
        place_pp = f"М. {city}/UKR"
    ds_city = transliterate_ua(city)
    place_ds = f"{ds_city}, {reg_en} REG, UKRAINE"
    letters = rng.choice(["FA", "FB", "FC", "FE", "FH", "GK", "GN", "FS", "FX", "EP", "EK"])
    return Person(
        surname=rng.choice(SURNAMES),
        given=rng.choice(GIVEN_F if sex == "F" else GIVEN_M),
        sex=sex,
        birth=birth,
        issue=issue,
        expiry=issue.replace(year=issue.year + 10),
        number=f"{letters}{rng.randrange(10**6):06d}",
        authority=f"{rng.randrange(1000, 9999)}",
        place_passport=place_pp,
        place_ds160=place_ds,
        record=f"{birth:%Y%m%d}-{rng.randrange(10**5):05d}",
    )


def pp_date(d: date) -> str:
    return f"{d.day:02d} {UA_MON[d.month - 1]}/{EN_MON[d.month - 1]} {d.year % 100:02d}"


def ds_date(d: date) -> str:
    return f"{d.day:02d} {EN_FULL[d.month - 1]} {d.year}"


def mrz_lines(p: Person) -> list[str]:
    sur, giv = transliterate_ua(p.surname), transliterate_ua(p.given)
    l1 = f"P<UKR{sur.replace('-', '<')}<<{giv.replace(' ', '<')}".ljust(44, "<")[:44]
    num = p.number.ljust(9, "<")
    dob, exp = f"{p.birth:%y%m%d}", f"{p.expiry:%y%m%d}"
    opt = p.record.replace("-", "").ljust(14, "<")
    core = f"{num}{check_digit(num)}UKR{dob}{check_digit(dob)}{p.sex}{exp}{check_digit(exp)}"
    core += f"{opt}{check_digit(opt)}"
    comp = check_digit(core[0:10] + core[13:20] + core[21:43])
    return [l1, core + str(comp)]


# ------------------------------------------------------------------ rendering on the template


SLOTS = {  # specimen text -> slot name (located by OCR on the template)
    "XX000000": "number", "TKA": "surname", "MAP": "given", "24 CEP": "birth",
    "1234567890": "record", "Ж/F": "sex", "KИЇB": "place", "25 BEP/SEP13": "issue",
    "XXXX": "authority", "25 BEP/SEP23": "expiry", "P<UKR": "mrz1", "XX000000<": "mrz2",
}  # fmt: skip


def locate_slots(engine, template) -> dict[str, tuple[int, int, int, int]]:
    boxes = {}
    for ln in engine.read(template):
        for key, slot in SLOTS.items():
            if slot in boxes:
                continue
            hit = ln.text.startswith(key) if slot in ("mrz1", "mrz2", "number") else key in ln.text
            if slot == "number" and "<" in ln.text:
                hit = False
            if hit:
                boxes[slot] = (int(ln.x0), int(ln.y0), int(ln.x1), int(ln.y1))
    missing = set(SLOTS.values()) - set(boxes)
    if missing:
        raise SystemExit(f"template slots not found: {missing}")
    return boxes


def render(template, boxes, p: Person) -> np.ndarray:
    img = template.copy()
    mask = np.zeros(img.shape[:2], np.uint8)
    for x0, y0, x1, y1 in boxes.values():
        cv2.rectangle(mask, (x0 - 4, y0 - 3), (x1 + 6, y1 + 3), 255, -1)
    img = cv2.inpaint(img, mask, 5, cv2.INPAINT_TELEA)
    pil = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
    d = ImageDraw.Draw(pil)
    sur_l, giv_l = transliterate_ua(p.surname), transliterate_ua(p.given)
    values = {
        "number": p.number, "surname": f"{p.surname}/{sur_l}", "given": f"{p.given}/{giv_l}",
        "birth": pp_date(p.birth), "record": p.record,
        "sex": "Ж/F" if p.sex == "F" else "Ч/M", "place": p.place_passport,
        "issue": pp_date(p.issue), "authority": p.authority, "expiry": pp_date(p.expiry),
    }  # fmt: skip
    for slot, text in values.items():
        x0, y0, x1, y1 = boxes[slot]
        font = ImageFont.truetype(FONT, int((y1 - y0) * 0.95))
        d.text((x0, y0 - (y1 - y0) * 0.05), text, font=font, fill=(25, 25, 30))
    for slot, line in zip(("mrz1", "mrz2"), mrz_lines(p), strict=True):
        x0, y0, x1, y1 = boxes[slot]
        size = int((y1 - y0) * 1.05)
        font = ImageFont.truetype(MONO, size)
        step = (x1 - x0) / 44
        for i, ch in enumerate(line):
            d.text((x0 + i * step, y0), ch, font=font, fill=(10, 10, 10))
    return cv2.cvtColor(np.asarray(pil), cv2.COLOR_RGB2BGR)


def degrade(img: np.ndarray, kind: str, rng: random.Random) -> np.ndarray:
    h, w = img.shape[:2]
    if kind == "clean":
        return img
    if kind == "blur":
        return cv2.GaussianBlur(img, (5, 5), 1.4)
    if kind == "jpeg":
        return cv2.imdecode(cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 40])[1], 1)
    if kind == "tilt":
        m = cv2.getRotationMatrix2D((w / 2, h / 2), rng.uniform(-4, 4), 1.0)
        return cv2.warpAffine(img, m, (w, h), borderValue=(235, 235, 235))
    if kind == "glare":
        yy, xx = np.mgrid[0:h, 0:w]
        cx, cy = rng.uniform(0.3, 0.8) * w, rng.uniform(0.2, 0.7) * h
        spot = np.exp(-(((xx - cx) / (0.12 * w)) ** 2 + ((yy - cy) / (0.15 * h)) ** 2) / 2)
        return np.clip(img.astype(np.float32) + spot[..., None] * 140, 0, 255).astype(np.uint8)
    if kind == "perspective":
        src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
        j = 0.04
        dst = np.float32([[w * rng.uniform(0, j), h * rng.uniform(0, j)],
                          [w * (1 - rng.uniform(0, j)), h * rng.uniform(0, j)],
                          [w, h], [0, h]])  # fmt: skip
        return cv2.warpPerspective(img, cv2.getPerspectiveTransform(src, dst), (w, h),
                                   borderValue=(200, 200, 200))  # fmt: skip
    if kind == "small":
        return cv2.resize(img, (w * 6 // 10, h * 6 // 10), interpolation=cv2.INTER_AREA)
    if kind == "combo":
        return degrade(degrade(degrade(img, "tilt", rng), "blur", rng), "jpeg", rng)
    # ---- harsh set (real-world phone photos)
    if kind == "dark":  # dim room: dark, low contrast, sensor noise
        out = img.astype(np.float32) * 0.42 + 18
        out += np.random.default_rng(rng.randrange(10**6)).normal(0, 7, img.shape)
        return np.clip(out, 0, 255).astype(np.uint8)
    if kind == "shadow":  # hand/phone shadow across part of the page
        yy, xx = np.mgrid[0:h, 0:w]
        ang = rng.uniform(0, np.pi)
        t = np.cos(ang) * xx / w + np.sin(ang) * yy / h
        t = (t - t.min()) / (t.max() - t.min())
        mask = 0.38 + 0.62 * np.clip((t - 0.35) * 3, 0, 1)
        return np.clip(img.astype(np.float32) * mask[..., None], 0, 255).astype(np.uint8)
    if kind == "motion":  # shaky hands
        k = np.zeros((9, 9), np.float32)
        k[4, :] = 1 / 9
        m = cv2.getRotationMatrix2D((4, 4), rng.uniform(-30, 30), 1)
        k = cv2.warpAffine(k, m, (9, 9))
        return cv2.filter2D(img, -1, k / k.sum())
    if kind == "desk":  # passport lying on a desk, shot at an angle, page fills ~55%
        canvas_w, canvas_h = int(w * 1.7), int(h * 1.9)
        bg = np.full((canvas_h, canvas_w, 3), (60, 95, 135), np.uint8)  # wooden-ish brown (BGR)
        noise = np.random.default_rng(rng.randrange(10**6)).normal(0, 12, bg.shape)
        bg = np.clip(bg + noise, 0, 255).astype(np.uint8)
        x0, y0 = int(canvas_w * 0.2), int(canvas_h * 0.24)
        j = 0.06
        src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
        dst = np.float32([[x0 + w * rng.uniform(0, j), y0 + h * rng.uniform(0, j)],
                          [x0 + w * (1 - rng.uniform(0, j)), y0 + h * rng.uniform(0, j)],
                          [x0 + w * (1 - rng.uniform(0, j)), y0 + h * (1 - rng.uniform(0, j))],
                          [x0 + w * rng.uniform(0, j),
                           y0 + h * (1 - rng.uniform(0, j))]])  # fmt: skip
        m = cv2.getPerspectiveTransform(src, dst)
        page = cv2.warpPerspective(img, m, (canvas_w, canvas_h))
        mask = cv2.warpPerspective(np.full((h, w), 255, np.uint8), m, (canvas_w, canvas_h))
        out = np.where(mask[..., None] > 0, page, bg)
        out = cv2.resize(out, (1600, int(1600 * canvas_h / canvas_w)), interpolation=cv2.INTER_AREA)
        return degrade(out, "jpeg", rng)
    if kind == "messenger":  # forwarded through a messenger: tiny and heavily compressed
        small = cv2.resize(img, (w * 45 // 100, h * 45 // 100), interpolation=cv2.INTER_AREA)
        return cv2.imdecode(cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 30])[1], 1)
    if kind == "hard":  # everything at once
        return degrade(degrade(degrade(img, "dark", rng), "motion", rng), "desk", rng)
    # ---- blurry set (out-of-focus phone photos: small label text is the first to go)
    if kind == "heavyblur":
        return cv2.GaussianBlur(img, (0, 0), 2.4)
    if kind == "smallblur":  # low-resolution and out of focus
        return cv2.GaussianBlur(degrade(img, "small", rng), (0, 0), 1.5)
    if kind == "blurjpeg":
        return degrade(cv2.GaussianBlur(img, (0, 0), 2.0), "jpeg", rng)
    raise ValueError(kind)


DEGRADATIONS = ["clean", "blur", "jpeg", "tilt", "glare", "perspective", "small", "combo"]
HARSH = ["dark", "shadow", "motion", "desk", "messenger", "hard"]
BLURRY = ["clean", "blur", "heavyblur", "smallblur", "blurjpeg", "motion", "messenger"]
# Data-page text only, as a real client sent it: no portrait, no MRZ (template coordinates).
CROP = (slice(60, 700), slice(415, 1404))


# ------------------------------------------------------------------ DS-160 + planted errors


def ds160_fields(p: Person) -> dict[str, str]:
    return {
        "Name Provided": f"{transliterate_ua(p.surname)}, {transliterate_ua(p.given)}",
        "Full Name in Native Alphabet": f"{p.surname} {p.given}",
        "Sex": "FEMALE" if p.sex == "F" else "MALE",
        "Date of Birth": ds_date(p.birth),
        "Country/Region of Birth": p.place_ds160,
        "Country/Region of Origin (Nationality)": "UKRAINE",
        "Passport/Travel Document Number": p.number,
        "Country/Authority that Issued Passport/Travel Document": "UKRAINE",
        "City where issued": p.authority,
        "Issuance Date": ds_date(p.issue),
        "Expiration Date": ds_date(p.expiry),
    }


PLANTABLE = {
    "surname": ("Name Provided", FieldId.SURNAME),
    "given": ("Name Provided", FieldId.GIVEN_NAMES),
    "native": ("Full Name in Native Alphabet", FieldId.NATIVE_NAME),
    "sex": ("Sex", FieldId.SEX),
    "birth": ("Date of Birth", FieldId.BIRTH_DATE),
    "place": ("Country/Region of Birth", FieldId.PLACE_OF_BIRTH),
    "number": ("Passport/Travel Document Number", FieldId.DOC_NUMBER),
    "authority": ("City where issued", FieldId.AUTHORITY),
    "issue": ("Issuance Date", FieldId.ISSUE_DATE),
    "expiry": ("Expiration Date", FieldId.EXPIRY_DATE),
}


def _swap_char(s: str, rng: random.Random, alphabet: str) -> str:
    idx = [i for i, c in enumerate(s) if c in alphabet]
    i = rng.choice(idx)
    return s[:i] + rng.choice([c for c in alphabet if c != s[i]]) + s[i + 1 :]


def plant(fields: dict[str, str], p: Person, kind: str, rng, cities) -> None:
    label = PLANTABLE[kind][0]
    if kind in ("surname", "given"):
        sur, giv = fields[label].split(", ")
        if kind == "surname":
            sur = _swap_char(sur, rng, "AEIOUY")
        else:
            giv = _swap_char(giv, rng, "AEIOUY")
        fields[label] = f"{sur}, {giv}"
    elif kind == "native":
        fields[label] = _swap_char(fields[label], rng, "АЕИІОУЯЮЄ")
    elif kind == "sex":
        fields[label] = "MALE" if fields[label] == "FEMALE" else "FEMALE"
    elif kind in ("birth", "issue", "expiry"):
        d = {"birth": p.birth, "issue": p.issue, "expiry": p.expiry}[kind]
        d = d + timedelta(days=rng.choice([-1, 1])) if rng.random() < 0.5 else d.replace(
            year=d.year + rng.choice([-1, 1]))  # fmt: skip
        fields[label] = ds_date(d)
    elif kind == "place":
        while True:
            city, region = rng.choice(cities)
            if REGIONS.get(region) and transliterate_ua(city) not in fields[label]:
                break
        fields[label] = f"{transliterate_ua(city)}, {REGIONS[region].english[0]} REG, UKRAINE"
    elif kind in ("number", "authority"):
        fields[label] = _swap_char(fields[label], rng, "0123456789")


# ------------------------------------------------------------------ evaluation


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("n", nargs="?", type=int, default=40)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--save", type=Path, help="save generated passports + failures here")
    ap.add_argument("--harsh", action="store_true", help="use the harsh real-world photo set")
    ap.add_argument("--deep", action="store_true", help="use «Ретельне сканування» (deep mode)")
    ap.add_argument("--blurry", action="store_true", help="use the out-of-focus photo set")
    ap.add_argument("--crop", action="store_true", help="crop to the page text (no photo, no MRZ)")
    args = ap.parse_args()
    degr_set = HARSH if args.harsh else BLURRY if args.blurry else DEGRADATIONS

    rng = random.Random(args.seed)
    engine = OcrEngine()
    template = cv2.imread(str(TEMPLATE))
    boxes = locate_slots(engine, template)
    cities = _cities()
    if args.save:
        args.save.mkdir(parents=True, exist_ok=True)

    planted_out: Counter = Counter()
    clean_out: Counter = Counter()
    per_field: dict[FieldId, Counter] = defaultdict(Counter)
    per_degr: dict[str, Counter] = defaultdict(Counter)
    problems: list[str] = []
    t0 = time.time()

    for i in range(args.n):
        p = make_person(rng, cities)
        kind_d = degr_set[i % len(degr_set)]
        page = render(template, boxes, p)
        if args.crop:
            page = np.ascontiguousarray(page[CROP])
        img = degrade(page, kind_d, rng)
        fields = ds160_fields(p)
        planted = rng.choice(list(PLANTABLE)) if rng.random() < 0.5 else None
        if planted:
            plant(fields, p, planted, rng, cities)
        text = "\n".join(f"{k}:\t{v}" for k, v in fields.items())
        result = compare(extract_from_text(text), read_passport(engine, img, deep=args.deep))
        planted_fid = PLANTABLE[planted][1] if planted else None
        if args.save:
            cv2.imwrite(str(args.save / f"{i:03d}_{kind_d}.jpg"), img)

        if not result.rows:
            problems.append(f"#{i} [{kind_d}] whole check failed: {result.verdict}")
            per_degr[kind_d]["unreadable"] += 1
            continue
        for row in result.rows:
            if row.field is planted_fid:
                planted_out[row.status] += 1
                if row.status is Status.MATCH:
                    problems.append(f"#{i} [{kind_d}] MISSED planted {planted}: "
                                    f"ds={row.ds160!r} pp={row.passport!r}")  # fmt: skip
            else:
                clean_out[row.status] += 1
                per_field[row.field][row.status] += 1
                per_degr[kind_d][row.status] += 1
                if row.status is Status.MISMATCH:
                    problems.append(f"#{i} [{kind_d}] FALSE ALARM {row.field.value}: "
                                    f"ds={row.ds160!r} pp={row.passport!r}")  # fmt: skip

    n_planted = sum(planted_out.values())
    n_clean = sum(clean_out.values())
    print(f"\n{args.n} synthetic passports, {time.time() - t0:.0f}s "
          f"({(time.time() - t0) / args.n:.1f}s each)\n")  # fmt: skip
    print(f"PLANTED ERRORS ({n_planted}):")
    print(f"  caught (❌)        {planted_out[Status.MISMATCH]:4d}")
    print(f"  flagged (⚠️)        {planted_out[Status.CHECK]:4d}")
    print(f"  MISSED (✅) !!!     {planted_out[Status.MATCH]:4d}")
    print(f"\nCORRECT FIELDS ({n_clean}):")
    for st, label in ((Status.MATCH, "✅ match"), (Status.CHECK, "⚠️ check"),
                      (Status.MISMATCH, "❌ FALSE ALARM")):  # fmt: skip
        print(f"  {label:16} {clean_out[st]:4d}  ({clean_out[st] / max(1, n_clean):.0%})")
    print("\nper field (correct fields): match / check / false alarm")
    for fid in FieldId:
        c = per_field.get(fid)
        if c:
            print(f"  {fid.value:16} {c[Status.MATCH]:4d} {c[Status.CHECK]:4d} "
                  f"{c[Status.MISMATCH]:4d}")  # fmt: skip
    print("\nper degradation: match / check / false alarm / unreadable")
    for k in degr_set:
        c = per_degr.get(k, Counter())
        print(f"  {k:12} {c[Status.MATCH]:4d} {c[Status.CHECK]:4d} {c[Status.MISMATCH]:4d} "
              f"{c['unreadable']:4d}")  # fmt: skip
    if problems:
        print("\nPROBLEMS:")
        for line in problems:
            print("  " + line)
    return 1 if planted_out[Status.MATCH] else 0


if __name__ == "__main__":
    raise SystemExit(main())
