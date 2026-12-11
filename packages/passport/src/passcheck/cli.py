"""Developer / support command line.

    python -m passcheck check --passport P.jpg --ds160 page1.png page2.png [--ds160-text t.txt]
    python -m passcheck --self-test

The self-test runs the full pipeline on bundled public-domain specimen images, offline, and is
meant to verify an installed copy on the target PC.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from zvirka_core.console import setup_console
from zvirka_core.imaging import ImageLoadError, load_image
from zvirka_core.resources import bundled

from . import strings_uk as S
from .models import CheckResult, FieldId, Status, Verdict

SELFTEST_DIR = Path(__file__).resolve().parent / "selftest"


def _selftest_dir() -> Path:
    return bundled("passcheck", "selftest")


# Expected statuses for the bundled specimen set (authority is "XXXX" on the specimen).
SELFTEST_EXPECTED = {
    FieldId.SURNAME: Status.MATCH,
    FieldId.GIVEN_NAMES: Status.MATCH,
    FieldId.NATIVE_NAME: Status.MATCH,
    FieldId.SEX: Status.MATCH,
    FieldId.BIRTH_DATE: Status.MATCH,
    FieldId.PLACE_OF_BIRTH: Status.MATCH,
    FieldId.NATIONALITY: Status.MATCH,
    FieldId.DOC_NUMBER: Status.MATCH,
    FieldId.ISSUING_COUNTRY: Status.MATCH,
    FieldId.AUTHORITY: Status.MATCH,
    FieldId.ISSUE_DATE: Status.MATCH,
    FieldId.EXPIRY_DATE: Status.MATCH,
}


def format_result(result: CheckResult) -> str:
    out = [f"== {S.VERDICTS[result.verdict]}"]
    for r in result.rows:
        icon = S.STATUS_ICONS[r.status]
        note = f"  — {S.REASONS[r.reason]}" if r.reason else ""
        out.append(
            f"{icon} {S.FIELD_LABELS[r.field]:28} DS-160: {r.ds160 or '—':32} "
            f"Паспорт: {r.passport or '—'}{note}"
        )
    return "\n".join(out)


def run_selftest() -> int:
    from zvirka_core.ocr.engine import OcrEngine

    from .pipeline import run_check

    t = time.time()
    d = _selftest_dir()
    engine = OcrEngine()
    result = run_check(
        engine,
        load_image(d / "ua_passport_specimen.jpg"),
        [
            load_image(d / "ds160_specimen_personal.png"),
            load_image(d / "ds160_specimen_passport.png"),
        ],
    )
    print(format_result(result))
    got = {r.field: r.status for r in result.rows}
    ok = result.verdict is Verdict.ALL_MATCH and got == SELFTEST_EXPECTED
    print(f"\nself-test: {'OK' if ok else 'FAILED'} ({time.time() - t:.1f}s)")
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    setup_console()
    ap = argparse.ArgumentParser(prog="passcheck")
    ap.add_argument("--self-test", action="store_true", help="verify the installation offline")
    sub = ap.add_subparsers(dest="cmd")
    chk = sub.add_parser("check", help="compare DS-160 inputs with a passport image")
    chk.add_argument("--passport", required=True)
    chk.add_argument("--ds160", nargs="*", default=[], help="DS-160 review-page screenshots")
    chk.add_argument("--ds160-text", help="text file copied from the DS-160 review page")
    chk.add_argument("--deep", action="store_true", help="thorough (slower) passport scan")
    hw = sub.add_parser("handwriting", help="photos of handwritten pages -> text / .docx / .txt")
    hw.add_argument("images", nargs="+")
    hw.add_argument("--out", help="save to this .docx or .txt file (otherwise print)")
    hw.add_argument("--no-spellfix", action="store_true", help="don't fix і/и-type OCR swaps")
    hw.add_argument("--ai", action="store_true", help="local AI model (slower, reads cursive)")
    args = ap.parse_args(argv)

    if args.self_test:
        return run_selftest()
    if args.cmd == "handwriting":
        return _handwriting(args)
    if args.cmd != "check":
        ap.print_help()
        return 2

    from zvirka_core.ocr.engine import OcrEngine

    from .pipeline import run_check

    try:
        passport = load_image(args.passport)
        ds_images = [load_image(p) for p in args.ds160]
    except ImageLoadError as exc:
        print(f"{S.ERROR_IMAGE_LOAD}: {exc}", file=sys.stderr)
        return 2
    text = Path(args.ds160_text).read_text(encoding="utf-8") if args.ds160_text else None
    t = time.time()
    result = run_check(OcrEngine(), passport, ds_images, text, deep=args.deep)
    print(format_result(result))
    print(f"\n({time.time() - t:.1f}s)")
    return 0


def _handwriting(args) -> int:
    from rukopys import strings_uk as HS
    from rukopys.export import save_docx, save_txt
    from rukopys.handwriting import recognize
    from zvirka_core.ocr.engine import OcrEngine

    try:
        images = [load_image(p) for p in args.images]
    except ImageLoadError as exc:
        print(f"{S.ERROR_IMAGE_LOAD}: {exc}", file=sys.stderr)
        return 2
    t = time.time()
    if args.ai:
        from rukopys.handwriting import recognize_ai
        from rukopys.vlm import locate

        runtime = locate()
        if runtime is None:
            print(HS.HW_AI_NOT_INSTALLED, file=sys.stderr)
            return 2
        result = recognize_ai(OcrEngine(), images, runtime, spellfix=not args.no_spellfix)
    else:
        result = recognize(OcrEngine(), images, spellfix=not args.no_spellfix)
    if args.out:
        (save_docx if args.out.lower().endswith(".docx") else save_txt)(args.out, result.text)
        print(HS.HW_INFO_SAVED.format(path=args.out))
    else:
        print(result.text)
    unc = sum(r.uncertain for r in result.rows)
    print(f"\n({len(result.rows)} rows, {unc} uncertain, {result.corrected_words} words fixed, "
          f"{time.time() - t:.1f}s)", file=sys.stderr)  # fmt: skip
    return 0
