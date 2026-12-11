"""Build the bundled Ukrainian settlements gazetteer from the КАТОТТГ codifier.

Source: mykhailoklimnyk/ua-administrative-codes release 0.1.0, katottg.csv (CC BY 4.0),
compiled from the official Ukrainian codifier (наказ Мінрозвитку № 290, 2020).

Usage:
    uv run python scripts/build_places.py path/to/katottg.csv

Writes src/zvirka_core/data/places_ua.tsv.gz with one row per settlement:
    NAME_UPPER <TAB> category (М місто, Т смт, Щ/Х селище, С село, К спецстатус) <TAB> region key
"""

from __future__ import annotations

import csv
import gzip
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from zvirka_core.places import REGIONS, region_key_from_ukrainian  # noqa: E402

OUT = ROOT / "src" / "zvirka_core" / "data" / "places_ua.tsv.gz"


def main(src: str) -> None:
    rows: set[tuple[str, str, str]] = set()
    with open(src, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            cat = r["category"]
            if cat not in ("М", "Т", "Щ", "Х", "С"):
                continue
            key = region_key_from_ukrainian(r["region"])
            if key is None:
                raise SystemExit(f"unknown region: {r['region']!r}")
            rows.add((r["name"].upper().replace("’", "'").replace("ʼ", "'"), cat, key))
    rows.add(("КИЇВ", "К", "KYIV_CITY"))
    rows.add(("СЕВАСТОПОЛЬ", "К", "SEVASTOPOL_CITY"))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(OUT, "wt", encoding="utf-8", compresslevel=9) as out:
        out.write("# Source: КАТОТТГ via github.com/mykhailoklimnyk/ua-administrative-codes "
                  "(CC BY 4.0)\n")  # fmt: skip
        for name, cat, key in sorted(rows):
            out.write(f"{name}\t{cat}\t{key}\n")
    print(f"wrote {OUT.relative_to(ROOT)}: {len(rows)} settlements, {len(REGIONS)} regions")


if __name__ == "__main__":
    main(sys.argv[1])
