"""Fix typical OCR letter swaps in Ukrainian text with a word list (offline).

The recognizer learned more Russian than Ukrainian, so it often reads `і` as `и` (Мисце, Освита)
and sometimes `є`/`е`, `ї`/`і`. A word is changed ONLY if it is not a known Ukrainian word and
exactly the best-scoring variant from a small set of look-alike substitutions is. Names, rare
words and numbers are left alone, so the correction cannot invent text.
"""

from __future__ import annotations

import gzip
import re
import sys
from functools import lru_cache
from pathlib import Path

from .normalize import fold_to_cyrillic

# lower-case look-alike swaps the recognizer makes in Ukrainian text
_SWAPS = {"и": "і", "і": "иї", "е": "є", "є": "е", "ї": "і", "г": "ґ", "б": "в", "в": "б"}
_TOKEN = re.compile(r"[A-Za-zА-ЩЬЮЯҐЄІЇа-щьюяґєії'’ʼ]+")
_CYR = re.compile(r"[А-ЩЬЮЯҐЄІЇа-щьюяґєії]")
_RARE = 5  # a known word this rare may be a typo in the source word list ...
_DOMINANCE = 30  # ... if a one-letter look-alike variant is at least this much more common


@lru_cache(maxsize=1)
def _words() -> dict[str, int]:
    base = getattr(sys, "_MEIPASS", None)
    path = (
        Path(base) / "passcheck" / "data" / "uk_words.tsv.gz"
        if base
        else Path(__file__).resolve().parent / "data" / "uk_words.tsv.gz"
    )
    out: dict[str, int] = {}
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            if line.startswith("#"):
                continue
            w, _, n = line.rstrip("\n").partition("\t")
            out[w] = int(n or 1)
    return out


def is_word(w: str) -> bool:
    return w.lower().replace("’", "'").replace("ʼ", "'") in _words()


def _match_case(src: str, dst: str) -> str:
    if src.isupper() and len(src) > 1:
        return dst.upper()
    if src[:1].isupper():
        return dst[:1].upper() + dst[1:]
    return dst


# Handwritten Cyrillic that the recognizer outputs as Latin letters (cursive в looks like b,
# и like u, т like m, ...). Lower case; each Latin letter maps to its plausible Cyrillic letters.
_LATIN_CURSIVE = {
    "a": "а", "b": "вбь", "c": "с", "e": "е", "i": "і", "k": "к", "m": "мт", "n": "п",
    "o": "о", "p": "р", "r": "г", "t": "т", "u": "и", "x": "х", "y": "у", "h": "н",
}  # fmt: skip


def _from_latin_cursive(token: str) -> str | None:
    """'Ocbita' -> 'Освіта' if some reading is a known Ukrainian word (most frequent wins)."""
    low = token.lower()
    if len(low) < 4 or any(ch not in _LATIN_CURSIVE and not _CYR.match(ch) for ch in low):
        return None
    cands = [""]
    for ch in low:
        opts = _LATIN_CURSIVE.get(ch, ch)
        cands = [c + o for c in cands for o in opts]
        if len(cands) > 256:
            return None
    words = _words()
    best = max(cands, key=lambda c: words.get(c, 0))
    return _match_case(token, best) if words.get(best, 0) > 0 else None


def correct_word(token: str, ukrainian_context: bool = True) -> str:
    """Return the corrected word, or the token unchanged.

    `ukrainian_context`: the surrounding line contains Cyrillic words, so a Latin-looking token
    is probably Ukrainian cursive misread as Latin. In an all-Latin line it is left alone.
    """
    if ukrainian_context and len(token) >= 4 and re.search(r"[A-Za-z]", token):
        cursive = _from_latin_cursive(token)
        if cursive:
            return cursive
    if not _CYR.search(token) or len(token) < 3:
        return token
    # Mostly-Cyrillic word with Latin look-alikes (OCR mixes scripts): fold to Cyrillic first.
    folded = token
    if re.search(r"[A-Za-z]", token):
        cyr = fold_to_cyrillic(token)
        folded = _match_case(token, cyr.lower()) if not re.search(r"[A-Za-z]", cyr) else token
    low = folded.lower().replace("’", "'").replace("ʼ", "'")
    words = _words()
    if low in words:
        # Known word. Fix it only if it's a rare typo of a far more common word
        # ("призвище" 3 vs "прізвище" 150); real word pairs (кит/кіт, квитка/квітка) stay.
        n = words[low]
        if n <= _RARE:
            for i, ch in enumerate(low):
                for repl in _SWAPS.get(ch, ""):
                    v = low[:i] + repl + low[i + 1 :]
                    if words.get(v, 0) >= _DOMINANCE * n:
                        return _match_case(folded, v)
        return folded
    best, best_n = None, 0
    frontier = {low}
    for _ in range(2):  # up to two swaps
        nxt = set()
        for cand in frontier:
            for i, ch in enumerate(cand):
                for repl in _SWAPS.get(ch, ""):
                    v = cand[:i] + repl + cand[i + 1 :]
                    nxt.add(v)
                    n = words.get(v, 0)
                    if n > best_n:
                        best, best_n = v, n
        if best:
            break
        frontier = nxt
    return _match_case(folded, best) if best else folded


def correct_text(text: str) -> tuple[str, int]:
    """Correct every word; returns (text, number of words changed)."""
    changed = 0
    # Ukrainian context = the text has at least one Cyrillic word of 3+ letters.
    context = bool(re.search(r"[А-ЩЬЮЯҐЄІЇа-щьюяґєії]{3,}", text))

    def repl(m: re.Match) -> str:
        nonlocal changed
        fixed = correct_word(m.group(0), context)
        if fixed != m.group(0):
            changed += 1
        return fixed

    text = _TOKEN.sub(repl, text)
    text, n = fix_region_names(text)
    return text, changed + n


# ------------------------------------------------------------------ oblast names
# There are only 24 oblasts, so a misread name right before "обл." can be snapped to the
# one it must be ("Митомирська обл." -> "Житомирська обл.") — but only when exactly one oblast
# is close; otherwise the word is left as is.
_REGION_WORD = re.compile(
    r"([А-ЯҐЄІЇЁа-яґєіїё'’-]{5,})(\s+)(?=(?:обл\b|обл\.|област[іьи]))", re.IGNORECASE
)


@lru_cache(maxsize=1)
def _region_forms() -> dict[str, str]:
    """Every case form of every oblast adjective, lower case: 'житомирської' -> itself."""
    from .places import REGIONS

    forms: dict[str, str] = {}
    for r in REGIONS.values():
        adj = r.adjective.lower()
        if " " in adj:  # Crimea, Kyiv/Sevastopol cities: not "<adjective> обл."
            continue
        stem = adj[:-1]  # житомирськ-
        for ending in ("а", "ої", "ій"):
            forms[stem + ending] = stem + ending
    return forms


def fix_region_names(text: str) -> tuple[str, int]:
    from rapidfuzz.distance import Levenshtein

    forms = _region_forms()
    changed = 0

    def repl(m: re.Match) -> str:
        nonlocal changed
        word = m.group(1)
        low = word.lower().replace("’", "'")
        if low in forms:
            return m.group(0)
        limit = 1 if len(low) < 8 else 2
        scored = sorted((Levenshtein.distance(low, f), f) for f in forms)
        (best_d, best), second_d = scored[0], scored[1][0]
        if best_d > limit or second_d <= best_d:
            return m.group(0)  # nothing close, or two oblasts equally close: don't guess
        changed += 1
        return _match_case(word, best) + m.group(2)

    return _REGION_WORD.sub(repl, text), changed
