"""ISO/ICAO alpha-3 codes <-> English country names as the DS-160 shows them. Fully offline."""

from __future__ import annotations

import re
from functools import lru_cache

import pycountry

# ICAO 9303 codes that are not ISO 3166 alpha-3, plus the specimen state.
_ICAO_SPECIAL = {
    "D": "GERMANY",
    "UTO": "UTOPIA",
    "GBD": "UNITED KINGDOM",
    "GBN": "UNITED KINGDOM",
    "GBO": "UNITED KINGDOM",
    "GBP": "UNITED KINGDOM",
    "GBS": "UNITED KINGDOM",
    "RKS": "KOSOVO",
    "EUE": "EUROPEAN UNION",
    "UNO": "UNITED NATIONS",
    "XXA": "STATELESS",
    "XXB": "REFUGEE",
    "XXC": "REFUGEE",
}

# Spellings the DS-160 uses that differ from pycountry's names (and common aliases).
_ALIASES = {
    "UNITED KINGDOM": "GBR",
    "GREAT BRITAIN": "GBR",
    "RUSSIA": "RUS",
    "MOLDOVA": "MDA",
    "KOREA, SOUTH": "KOR",
    "SOUTH KOREA": "KOR",
    "KOREA, NORTH": "PRK",
    "IRAN": "IRN",
    "SYRIA": "SYR",
    "VIETNAM": "VNM",
    "TURKEY": "TUR",
    "TURKIYE": "TUR",
    "CZECH REPUBLIC": "CZE",
    "CZECHIA": "CZE",
    "BOLIVIA": "BOL",
    "VENEZUELA": "VEN",
    "TANZANIA": "TZA",
    "LAOS": "LAO",
    "BURMA": "MMR",
    "MACEDONIA": "MKD",
    "NORTH MACEDONIA": "MKD",
    "KOSOVO": "RKS",
    "PALESTINE": "PSE",
    "TAIWAN": "TWN",
    "UNITED STATES OF AMERICA": "USA",
    "UNITED STATES": "USA",
    "GERMANY": "DEU",
}


def _key(name: str) -> str:
    return re.sub(r"\s+", " ", name.upper().replace("'", "")).strip(" .,")


@lru_cache(maxsize=1)
def _name_index() -> dict[str, str]:
    index: dict[str, str] = {}
    for c in pycountry.countries:
        for attr in ("name", "official_name", "common_name"):
            value = getattr(c, attr, None)
            if value:
                index[_key(value)] = c.alpha_3
    index.update({_key(k): v for k, v in _ALIASES.items()})
    return index


def to_alpha3(name: str) -> str | None:
    """English country name (DS-160) -> alpha-3, or None if unknown."""
    return _name_index().get(_key(name))


def equivalent_codes(code: str) -> set[str]:
    """MRZ code -> set of alpha-3 codes it may correspond to (handles `D` and GBD/GBN/...)."""
    code = code.upper().strip("<")
    if code == "D":
        return {"DEU", "D"}
    if code.startswith("GB") and len(code) == 3:
        return {"GBR", code}
    return {code}


def country_matches(ds160_name: str, mrz_code: str) -> bool | None:
    """True/False when decidable; None when the DS-160 name is unknown (-> check by eye)."""
    alpha3 = to_alpha3(ds160_name)
    if alpha3 is None:
        return None
    return alpha3 in equivalent_codes(mrz_code)


def display_name(code: str) -> str:
    code = code.upper()
    if code in _ICAO_SPECIAL:
        return _ICAO_SPECIAL[code]
    c = pycountry.countries.get(alpha_3=code)
    return c.name.upper() if c else code
