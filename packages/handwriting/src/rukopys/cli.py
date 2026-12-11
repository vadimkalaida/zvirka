"""Developer / support command line of «Рукопис».

    rukopys-cli PAGE.jpg [PAGE2.jpg …] [--out text.docx|text.txt] [--no-spellfix] [--ai]
    rukopys-cli --self-test

The self-test reads a bundled sample page with ordinary OCR and checks that the AI model and
its runtime are installed (it does not run the model: that takes minutes). Offline.
"""

from __future__ import annotations

import argparse
import sys
import time

from zvirka_core.console import setup_console
from zvirka_core.imaging import ImageLoadError, load_image
from zvirka_core.resources import bundled

from . import strings_uk as S
from . import vlm

SELFTEST_IMAGE = ("selftest", "handwriting_sample.png")
SELFTEST_EXPECTED_TEXT = "Шевченка"


def run_selftest() -> int:
    from zvirka_core.ocr.engine import OcrEngine

    from .handwriting import recognize

    t = time.time()
    result = recognize(OcrEngine(), [load_image(bundled("rukopys", *SELFTEST_IMAGE))])
    ocr_ok = SELFTEST_EXPECTED_TEXT in result.text
    print(f"OCR: {'OK' if ocr_ok else 'FAILED'}")
    model_ok = vlm.locate() is not None
    print(f"AI model: {'OK' if model_ok else 'FAILED — ' + S.HW_AI_NOT_INSTALLED}")
    ok = ocr_ok and model_ok
    print(f"\nself-test: {'OK' if ok else 'FAILED'} ({time.time() - t:.1f}s)")
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    setup_console()
    ap = argparse.ArgumentParser(prog="rukopys-cli")
    ap.add_argument("--self-test", action="store_true", help="verify the installation offline")
    ap.add_argument("images", nargs="*", help="photos of handwritten pages")
    ap.add_argument("--out", help="save to this .docx or .txt file (otherwise print)")
    ap.add_argument("--no-spellfix", action="store_true", help="don't fix і/и-type OCR swaps")
    ap.add_argument("--ai", action="store_true", help="local AI model (slower, reads cursive)")
    args = ap.parse_args(argv)

    if args.self_test:
        return run_selftest()
    if not args.images:
        ap.print_help()
        return 2
    return _recognize(args)


def _recognize(args) -> int:
    from zvirka_core.ocr.engine import OcrEngine

    from .export import save_docx, save_txt
    from .handwriting import recognize

    try:
        images = [load_image(p) for p in args.images]
    except ImageLoadError as exc:
        print(f"{S.ERROR_IMAGE_LOAD}: {exc}", file=sys.stderr)
        return 2
    t = time.time()
    if args.ai:
        from .handwriting import recognize_ai

        runtime = vlm.locate()
        if runtime is None:
            print(S.HW_AI_NOT_INSTALLED, file=sys.stderr)
            return 2
        result = recognize_ai(OcrEngine(), images, runtime, spellfix=not args.no_spellfix)
    else:
        result = recognize(OcrEngine(), images, spellfix=not args.no_spellfix)
    if args.out:
        (save_docx if args.out.lower().endswith(".docx") else save_txt)(args.out, result.text)
        print(S.HW_INFO_SAVED.format(path=args.out))
    else:
        print(result.text)
    unc = sum(r.uncertain for r in result.rows)
    print(f"\n({len(result.rows)} rows, {unc} uncertain, {result.corrected_words} words fixed, "
          f"{time.time() - t:.1f}s)", file=sys.stderr)  # fmt: skip
    return 0
