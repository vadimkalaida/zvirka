"""Ukrainian places gazetteer: compare a passport place of birth with the DS-160 one.

Passport (Cyrillic): "М. ЧЕРКАСИ/UKR", "С. ВЕЛИКА ОЛЕКСАНДРІВКА/UKR", "ЗАПОРІЗЬКА ОБЛ./UKR".
DS-160 (Latin):      "ZAPORIZHZHIA, ZAPORIZHZHIA REG, UKRAINE", "KAMIANSKE, DNIPROPETROVSK OBLAST".

Bundled data (offline): every settlement from the official КАТОТТГ codifier with its region,
a hand-written table of the 27 regions, and the major city renames (old passports keep the
birth-certificate name, e.g. ДНІПРОПЕТРОВСЬК, while the DS-160 may use DNIPRO).
"""

from __future__ import annotations

import gzip
import re
import sys
from dataclasses import dataclass, field
from enum import StrEnum
from functools import lru_cache
from pathlib import Path

from rapidfuzz.distance import Levenshtein

from .countries import country_matches
from .normalize import fold_to_cyrillic, transliterate_ua


@dataclass(frozen=True)
class Region:
    key: str
    adjective: str  # "ЗАПОРІЗЬКА" (as in "ЗАПОРІЗЬКА ОБЛ.")
    english: tuple[str, ...]  # accepted Latin names in the DS-160 ("ZAPORIZHZHIA", ...)


# English forms: conventional English name, official transliteration of the adjective, and the
# regional centre's name (people often write "<CENTRE> REG").
REGIONS: dict[str, Region] = {r.key: r for r in (
    Region("CRIMEA", "АВТОНОМНА РЕСПУБЛІКА КРИМ", ("CRIMEA", "KRYM", "AR KRYM", "AUTONOMOUS REPUBLIC OF CRIMEA", "SIMFEROPOL")),
    Region("VINNYTSIA", "ВІННИЦЬКА", ("VINNYTSIA", "VINNYTSKA")),
    Region("VOLYN", "ВОЛИНСЬКА", ("VOLYN", "VOLYNSKA", "LUTSK")),
    Region("DNIPROPETROVSK", "ДНІПРОПЕТРОВСЬКА", ("DNIPROPETROVSK", "DNIPROPETROVSKA", "DNIPRO")),
    Region("DONETSK", "ДОНЕЦЬКА", ("DONETSK", "DONETSKA")),
    Region("ZHYTOMYR", "ЖИТОМИРСЬКА", ("ZHYTOMYR", "ZHYTOMYRSKA")),
    Region("ZAKARPATTIA", "ЗАКАРПАТСЬКА", ("ZAKARPATTIA", "ZAKARPATSKA", "TRANSCARPATHIA", "UZHHOROD")),
    Region("ZAPORIZHZHIA", "ЗАПОРІЗЬКА", ("ZAPORIZHZHIA", "ZAPORIZKA", "ZAPORIZHIA")),
    Region("IVANO_FRANKIVSK", "ІВАНО-ФРАНКІВСЬКА", ("IVANO-FRANKIVSK", "IVANO FRANKIVSK", "IVANO-FRANKIVSKA")),
    Region("KYIV", "КИЇВСЬКА", ("KYIV", "KYIVSKA", "KIEV")),
    Region("KIROVOHRAD", "КІРОВОГРАДСЬКА", ("KIROVOHRAD", "KIROVOHRADSKA", "KROPYVNYTSKYI")),
    Region("LUHANSK", "ЛУГАНСЬКА", ("LUHANSK", "LUHANSKA")),
    Region("LVIV", "ЛЬВІВСЬКА", ("LVIV", "LVIVSKA")),
    Region("MYKOLAIV", "МИКОЛАЇВСЬКА", ("MYKOLAIV", "MYKOLAIVSKA")),
    Region("ODESA", "ОДЕСЬКА", ("ODESA", "ODESKA", "ODESSA")),
    Region("POLTAVA", "ПОЛТАВСЬКА", ("POLTAVA", "POLTAVSKA")),
    Region("RIVNE", "РІВНЕНСЬКА", ("RIVNE", "RIVNENSKA")),
    Region("SUMY", "СУМСЬКА", ("SUMY", "SUMSKA")),
    Region("TERNOPIL", "ТЕРНОПІЛЬСЬКА", ("TERNOPIL", "TERNOPILSKA")),
    Region("KHARKIV", "ХАРКІВСЬКА", ("KHARKIV", "KHARKIVSKA")),
    Region("KHERSON", "ХЕРСОНСЬКА", ("KHERSON", "KHERSONSKA")),
    Region("KHMELNYTSKYI", "ХМЕЛЬНИЦЬКА", ("KHMELNYTSKYI", "KHMELNYTSKA")),
    Region("CHERKASY", "ЧЕРКАСЬКА", ("CHERKASY", "CHERKASKA")),
    Region("CHERNIVTSI", "ЧЕРНІВЕЦЬКА", ("CHERNIVTSI", "CHERNIVETSKA")),
    Region("CHERNIHIV", "ЧЕРНІГІВСЬКА", ("CHERNIHIV", "CHERNIHIVSKA")),
    Region("KYIV_CITY", "М. КИЇВ", ("KYIV", "KYIV CITY", "KIEV")),
    Region("SEVASTOPOL_CITY", "М. СЕВАСТОПОЛЬ", ("SEVASTOPOL",)),
)}  # fmt: skip

# Major renamed cities: old name (as it may appear in a passport) -> current name.
RENAMED_CITIES = {
    "ДНІПРОПЕТРОВСЬК": "ДНІПРО",
    "КІРОВОГРАД": "КРОПИВНИЦЬКИЙ",
    "КІРОВОГРАДЕ": "КРОПИВНИЦЬКИЙ",
    "ДНІПРОДЗЕРЖИНСЬК": "КАМ'ЯНСЬКЕ",
    "АРТЕМІВСЬК": "БАХМУТ",
    "ІЛЛІЧІВСЬК": "ЧОРНОМОРСЬК",
    "КОМСОМОЛЬСЬК": "ГОРІШНІ ПЛАВНІ",
    "КРАСНОАРМІЙСЬК": "ПОКРОВСЬК",
    "ДЗЕРЖИНСЬК": "ТОРЕЦЬК",
    "ДИМИТРОВ": "МИРНОГРАД",
    "ОРДЖОНІКІДЗЕ": "ПОКРОВ",
    "КОТОВСЬК": "ПОДІЛЬСЬК",
    "ЦЮРУПИНСЬК": "ОЛЕШКИ",
    "КУЗНЕЦОВСЬК": "ВАРАШ",
    "КРАСНИЙ ЛИМАН": "ЛИМАН",
    "СТАХАНОВ": "КАДІЇВКА",
    "СВЕРДЛОВСЬК": "ДОВЖАНСЬК",
    "КРАСНИЙ ЛУЧ": "ХРУСТАЛЬНИЙ",
    "КІРОВСЬК": "ГОЛУБІВКА",
    "ПЕРЕЯСЛАВ-ХМЕЛЬНИЦЬКИЙ": "ПЕРЕЯСЛАВ",
    "ВОЛОДИМИР-ВОЛИНСЬКИЙ": "ВОЛОДИМИР",
    "НОВОГРАД-ВОЛИНСЬКИЙ": "ЗВЯГЕЛЬ",
    "ЧЕРВОНОГРАД": "ШЕПТИЦЬКИЙ",
    "НОВОМОСКОВСЬК": "САМАР",
    "ЮЖНЕ": "ПІВДЕННЕ",
    "ПЕРШОТРАВЕНСЬК": "ШАХТАРСЬКЕ",
    "КРАСНОГРАД": "БЕРЕСТИН",
}

# Non-official Latin spellings people sometimes type in the DS-160 -> official transliteration.
LATIN_ALIASES = {
    "KIEV": "KYIV", "ODESSA": "ODESA", "LVOV": "LVIV", "KHARKOV": "KHARKIV",
    "ZAPOROZHYE": "ZAPORIZHZHIA", "ZAPOROZHE": "ZAPORIZHZHIA", "ZAPORIZHIA": "ZAPORIZHZHIA",
    "DNEPR": "DNIPRO", "NIKOLAEV": "MYKOLAIV", "CHERKASSY": "CHERKASY", "ROVNO": "RIVNE",
    "CHERNIGOV": "CHERNIHIV", "VINNITSA": "VINNYTSIA", "ZHITOMIR": "ZHYTOMYR",
}  # fmt: skip


def region_key_from_ukrainian(name: str) -> str | None:
    """'Запорізька область' / 'Київ' / 'Автономна Республіка Крим' -> region key."""
    up = name.upper().strip()
    if up in ("КИЇВ",):
        return "KYIV_CITY"
    if up in ("СЕВАСТОПОЛЬ",):
        return "SEVASTOPOL_CITY"
    if up in ("ЧОРНОБИЛЬ", "ПРИП'ЯТЬ", "ПРИП’ЯТЬ"):  # exclusion zone: listed separately
        return "KYIV"
    if up in ("АР КРИМ", "КРИМ", "АРК") or up.startswith("АР КРИМ"):
        return "CRIMEA"
    folded = _fold_i(up)  # OCR swaps І/И/Ї freely
    for r in REGIONS.values():
        if folded.startswith(_fold_i(r.adjective)):
            return r.key
    return None


def _fold_i(s: str) -> str:
    return s.translate(str.maketrans("ИЇ", "ІІ"))


@dataclass(frozen=True)
class Place:
    name: str  # current official Cyrillic name, upper case
    category: str  # М, Т, Щ, Х, С, К
    region: str


@lru_cache(maxsize=1)
def _folded_index() -> dict[str, list[str]]:
    """І/И/Ї-insensitive name index (OCR swaps these letters freely: КИЇВ -> КІІВ)."""
    by_name, _ = _gazetteer()
    index: dict[str, list[str]] = {}
    for name in by_name:
        index.setdefault(_fold_i(name), []).append(name)
    return index


@lru_cache(maxsize=1)
def _gazetteer() -> tuple[dict[str, list[Place]], dict[str, list[Place]]]:
    """(by Cyrillic name, by official transliteration). Loaded once, ~25k entries."""
    base = getattr(sys, "_MEIPASS", None)
    path = (
        Path(base) / "passcheck" / "data" / "places_ua.tsv.gz"
        if base
        else Path(__file__).resolve().parent / "data" / "places_ua.tsv.gz"
    )
    by_name: dict[str, list[Place]] = {}
    by_latin: dict[str, list[Place]] = {}
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            if line.startswith("#"):
                continue
            name, cat, region = line.rstrip("\n").split("\t")
            place = Place(name, cat, region)
            by_name.setdefault(name, []).append(place)
            by_latin.setdefault(transliterate_ua(name), []).append(place)
    return by_name, by_latin


def lookup_cyrillic(name: str, category: str | None = None) -> tuple[list[Place], bool]:
    """Places with this Cyrillic name (renames resolved). Returns (places, exact_match).

    If nothing matches exactly, snaps to a name one edit away (an OCR slip) when that is
    unambiguous - among places of the passport's category ("М." -> cities) if one was given.
    A snapped result is never "exact", so it can confirm a match but never prove a mismatch.
    """
    by_name, _ = _gazetteer()
    name = RENAMED_CITIES.get(name, name)
    if name in by_name:
        return by_name[name], True
    folded = _folded_index().get(_fold_i(name), [])
    if category and len(folded) > 1:
        folded = [n for n in folded if any(p.category in (category, "К") for p in by_name[n])]
    if len(folded) == 1:  # same name up to І/И/Ї confusion: as good as exact
        return by_name[folded[0]], True
    if len(name) >= 5:
        close = [n for n in by_name if abs(len(n) - len(name)) <= 1
                 and Levenshtein.distance(n, name, score_cutoff=1) <= 1]  # fmt: skip
        if category and len(close) > 1:
            close = [n for n in close if any(p.category in (category, "К") for p in by_name[n])]
        if len(close) == 1:
            return by_name[close[0]], False
    return [], False


def lookup_latin(name: str) -> list[Place]:
    _, by_latin = _gazetteer()
    name = LATIN_ALIASES.get(name, name)
    return list(by_latin.get(name, []))


def region_from_latin(text: str) -> str | None:
    """'ZAPORIZHZHIA REG' / 'DNIPROPETROVSK OBLAST' / 'LVIV REGION' -> region key."""
    t = re.sub(r"\b(REG|REGION|OBLAST|OBL|PROVINCE|RAION)\b\.?", "", text.upper())
    t = re.sub(r"[^A-Z\- ]", "", t).strip()
    t = LATIN_ALIASES.get(t, t)
    for r in REGIONS.values():
        if r.key == "KYIV_CITY":
            continue
        if t in r.english:
            return r.key
    return None


# ------------------------------------------------------------------ parsing both sides


@dataclass
class PassportPlace:
    settlement: str | None = None  # Cyrillic, prefix removed ("ЧЕРКАСИ")
    category_hint: str | None = None  # from the prefix: М / С / Т / Щ
    region: str | None = None  # region key when the passport names a region
    country: str | None = None  # MRZ-style code after the slash ("UKR")


_PREFIXES = {"М": "М", "МІСТО": "М", "С": "С", "СЕЛО": "С", "СМТ": "Т", "СЕЛ": "Щ",
             "СЕЛИЩЕ": "Щ"}  # fmt: skip


def parse_passport_place(text: str) -> PassportPlace:
    left, _, country = text.partition("/")
    out = PassportPlace(country=re.sub(r"[^A-Z]", "", country.upper()) or None)
    s = fold_to_cyrillic(left)
    for part in [p.strip(" .") for p in re.split(r"[,;]", s) if p.strip(" .")]:
        m = re.match(r"^(.+?)\s*ОБЛ(АСТЬ)?\.?$", part)
        if m:
            out.region = region_key_from_ukrainian(m.group(1))
            continue
        if region_key_from_ukrainian(part) == "CRIMEA":  # "АР КРИМ" has no "ОБЛ."
            out.region = "CRIMEA"
            continue
        m = re.match(r"^(МІСТО|СЕЛИЩЕ|СЕЛО|СМТ|СЕЛ|М|С)\.?\s*(.+)$", part)
        if m:
            out.category_hint = _PREFIXES[m.group(1)]
            out.settlement = m.group(2).strip()
        elif out.settlement is None:
            out.settlement = part
    return out


@dataclass
class Ds160Place:
    city: str | None = None
    region: str | None = None  # region key
    country: str | None = None  # as typed ("UKRAINE")
    parts: list[str] = field(default_factory=list)


def parse_ds160_place(text: str) -> Ds160Place:
    parts = [re.sub(r"\s+", " ", p).strip(" .") for p in text.upper().split(",")]
    parts = [p for p in parts if p]
    out = Ds160Place(parts=parts)
    if not parts:
        return out
    if len(parts) > 1 and country_matches(parts[-1], "UKR") is not None:
        out.country = parts.pop()
    out.city = re.sub(r"[^A-Z\- ']", "", parts[0]).replace("'", "").strip() if parts else None
    for p in parts[1:]:
        if re.search(r"\b(RAION|DISTRICT|RAYON)\b", p):
            continue
        key = region_from_latin(p)
        if key:
            out.region = key
    return out


# ------------------------------------------------------------------ comparison


class PlaceOutcome(StrEnum):
    MATCH = "match"
    REGION_MATCH = "region_match"  # passport names only the region, and it matches
    MISMATCH = "mismatch"  # both are known, different places / regions
    DS160_REGION_INCONSISTENT = "ds160_region_inconsistent"  # city ok, DS-160 region wrong
    UNKNOWN = "unknown"  # can't decide -> check by eye


def compare_places(passport_text: str, ds160_text: str) -> PlaceOutcome:
    pp = parse_passport_place(passport_text)
    ds = parse_ds160_place(ds160_text)

    if pp.country and pp.country != "UKR":
        # Born abroad: only the country and an exact transliterated city can be confirmed.
        if ds.country and country_matches(ds.country, pp.country) is False:
            return PlaceOutcome.MISMATCH
        if pp.settlement and ds.city and transliterate_ua(pp.settlement) == ds.city:
            return PlaceOutcome.MATCH
        return PlaceOutcome.UNKNOWN

    if ds.country and country_matches(ds.country, "UKR") is False and pp.country == "UKR":
        return PlaceOutcome.MISMATCH

    if pp.settlement:
        return _compare_settlement(pp, ds)
    if pp.region:
        return _compare_region_only(pp.region, ds)
    return PlaceOutcome.UNKNOWN


def _compare_settlement(pp: PassportPlace, ds: Ds160Place) -> PlaceOutcome:
    places, exact = lookup_cyrillic(pp.settlement, pp.category_hint)
    if pp.category_hint:
        same_kind = [p for p in places if p.category in (pp.category_hint, "К")]
        places = same_kind or places
    if pp.region:
        places = [p for p in places if p.region == pp.region] or places

    names_lat = {transliterate_ua(pp.settlement)}
    names_lat |= {transliterate_ua(p.name) for p in places}
    if ds.city and ds.city in names_lat or (ds.city and LATIN_ALIASES.get(ds.city) in names_lat):
        if ds.region and places and all(p.region != ds.region for p in places):
            # e.g. KYIV city with "KYIV REG" is fine (Kyiv city vs Kyiv oblast)
            if not ({p.region for p in places} == {"KYIV_CITY"} and ds.region == "KYIV"):
                return PlaceOutcome.DS160_REGION_INCONSISTENT
        return PlaceOutcome.MATCH

    # Different names: a confident mismatch only if both sides are real, known places.
    ds_places = lookup_latin(ds.city) if ds.city else []
    if exact and places and ds_places:
        pp_names = {p.name for p in places}
        if not pp_names & {p.name for p in ds_places}:
            return PlaceOutcome.MISMATCH
    return PlaceOutcome.UNKNOWN


def _compare_region_only(region: str, ds: Ds160Place) -> PlaceOutcome:
    ds_region = ds.region
    if ds_region is None and ds.city:
        regions = {p.region for p in lookup_latin(ds.city) if p.category in ("М", "К")}
        if len(regions) == 1:
            ds_region = regions.pop()
    if ds_region is None:
        return PlaceOutcome.UNKNOWN
    if ds_region == "KYIV_CITY":
        ds_region = "KYIV"
    if region == ds_region or {region, ds_region} == {"KYIV", "KYIV_CITY"}:
        return PlaceOutcome.REGION_MATCH
    return PlaceOutcome.MISMATCH
