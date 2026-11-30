"""Build the bundled Ukrainian word list used to fix typical OCR letter swaps in handwriting.

Source: hermitdave/FrequencyWords, content/2018/uk/uk_full.txt (word + frequency from
OpenSubtitles; data CC BY-SA 4.0, code MIT). Place names from the bundled КАТОТТГ gazetteer are
added so city/village names count as real words.

Usage:
    uv run python scripts/build_uk_words.py path/to/uk_full.txt

Writes src/passcheck/data/uk_words.tsv.gz  (word <TAB> frequency), lower case, Cyrillic only.
"""

from __future__ import annotations

import gzip
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from passcheck.places import _gazetteer  # noqa: E402

OUT = ROOT / "src" / "passcheck" / "data" / "uk_words.tsv.gz"
WORD = re.compile(r"^[а-щьюяґєії'’ʼ-]+$")


MALE = """олександр андрій сергій володимир іван дмитро микола петро юрій олег віктор василь
михайло богдан ярослав роман тарас ігор максим артем денис павло степан григорій федір
анатолій валерій віталій євген костянтин леонід станіслав вадим руслан антон назар остап
орест зіновій мирослав любомир святослав всеволод данило захар кирило марко матвій тимофій
ілля яким йосип семен борис геннадій едуард аркадій вʼячеслав валентин""".split()
FEMALE = """олена ольга тетяна наталія ірина світлана юлія оксана марія анна ганна людмила
галина валентина катерина вікторія дарина софія христина мар'яна ярослава богдана
зоряна лариса надія віра любов алла інна інеса ніна тамара зінаїда лідія раїса
антоніна поліна аліна анастасія єлизавета євгенія злата соломія уляна леся ліна
діана вероніка альона жанна майя кіра""".split()

_PATRONYMIC_EXCEPTIONS = {"ілля": ("ілліч", "іллівна"), "яким": ("якимович", "якимівна"),
                          "йосип": ("йосипович", "йосипівна")}  # fmt: skip


def patronymics(name: str) -> tuple[str, str]:
    """Standard Ukrainian patronymic forms (male, female) from a male given name."""
    if name in _PATRONYMIC_EXCEPTIONS:
        return _PATRONYMIC_EXCEPTIONS[name]
    if name.endswith("ій"):  # сергій -> сергійович / сергіївна
        return name + "ович", name[:-1] + "ївна"
    if name.endswith("а"):  # микола -> миколайович / миколаївна
        return name[:-1] + "айович", name[:-1] + "аївна"
    if name.endswith("о"):  # петро -> петрович / петрівна
        return name[:-1] + "ович", name[:-1] + "івна"
    return name + "ович", name + "івна"  # іван -> іванович / іванівна


def main(src: str) -> None:
    words: dict[str, int] = {}
    with open(src, encoding="utf-8") as f:
        for line in f:
            parts = line.split()
            if len(parts) != 2:
                continue
            w, n = parts[0].lower().replace("’", "'").replace("ʼ", "'"), int(parts[1])
            # Frequency >= 2 drops most subtitle typos; must contain a Ukrainian-only letter or be
            # common, to keep obvious Russian forms out of the "correct" set.
            if n >= 2 and WORD.match(w):
                words[w] = max(words.get(w, 0), n)
    for name in MALE + FEMALE:
        name = name.replace("ʼ", "'")
        words.setdefault(name, 20)
    for name in MALE:
        for form in patronymics(name.replace("ʼ", "'")):
            words.setdefault(form, 20)
    by_name, _ = _gazetteer()
    for name in by_name:
        for part in re.split(r"[\s-]+", name.lower()):
            if WORD.match(part):
                words.setdefault(part, 1)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(OUT, "wt", encoding="utf-8", compresslevel=9) as out:
        out.write(
            "# Source: FrequencyWords uk (OpenSubtitles, CC BY-SA 4.0) + КАТОТТГ places + names\n"
        )
        for w, n in sorted(words.items(), key=lambda kv: -kv[1]):
            out.write(f"{w}\t{n}\n")
    print(f"wrote {OUT.relative_to(ROOT)}: {len(words)} words")


if __name__ == "__main__":
    main(sys.argv[1])
