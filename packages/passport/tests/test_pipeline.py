"""End-to-end: images in -> results out, through the same function the GUI uses."""

from datetime import date
from pathlib import Path

import numpy as np

from passcheck.cli import SELFTEST_EXPECTED, main
from passcheck.models import FieldId, Status, Verdict
from passcheck.pipeline import run_check
from zvirka_core.ocr.engine import OcrEngine

FIXTURES = Path(__file__).parent / "fixtures"
TODAY = date(2026, 11, 30)


def _inputs(fixture_image):
    return (
        fixture_image("ua_passport_specimen.jpg"),
        [
            fixture_image("ds160_specimen_personal.png"),
            fixture_image("ds160_specimen_passport.png"),
        ],
    )


def test_end_to_end_specimen_all_match_with_network_blocked(no_network, fixture_image):  # AE7
    passport, ds_images = _inputs(fixture_image)
    result = run_check(OcrEngine(), passport, ds_images, today=TODAY)
    assert result.verdict is Verdict.ALL_MATCH
    assert {r.field: r.status for r in result.rows} == SELFTEST_EXPECTED


def test_pasted_text_gives_identical_result(engine, fixture_image):  # covers AE6
    passport, ds_images = _inputs(fixture_image)
    text = (FIXTURES / "ds160_specimen_paste.txt").read_text("utf-8")
    from_images = run_check(engine, passport, ds_images, today=TODAY)
    from_text = run_check(engine, passport, (), text, today=TODAY)
    assert from_images == from_text


def test_planted_typos_are_caught(engine, fixture_image):  # covers AE2
    passport, _ = _inputs(fixture_image)
    text = (FIXTURES / "ds160_specimen_paste.txt").read_text("utf-8")
    text = text.replace("XX000000", "XX000080").replace("24 AUGUST 1991", "24 AUGUST 1990")
    result = run_check(engine, passport, (), text, today=TODAY)
    statuses = {r.field: r.status for r in result.rows}
    assert result.verdict is Verdict.HAS_MISMATCH
    assert statuses[FieldId.DOC_NUMBER] is Status.MISMATCH
    assert statuses[FieldId.BIRTH_DATE] is Status.MISMATCH
    assert statuses[FieldId.SURNAME] is Status.MATCH


def test_wrong_image_in_passport_zone_is_unreadable(engine, fixture_image):  # covers AE5
    _, ds_images = _inputs(fixture_image)
    blank = np.full((800, 1200, 3), 255, np.uint8)
    result = run_check(engine, blank, ds_images, today=TODAY)
    assert result.verdict is Verdict.PASSPORT_UNREADABLE


def test_cli_selftest_passes(capsys):
    assert main(["--self-test"]) == 0
    assert "self-test: OK" in capsys.readouterr().out


def test_cli_check_command(capsys, fixture_image_path):
    code = main([
        "check",
        "--passport", str(fixture_image_path("ua_passport_specimen.jpg")),
        "--ds160-text", str(FIXTURES / "ds160_specimen_paste.txt"),
    ])  # fmt: skip
    assert code == 0
    assert "Все збігається" in capsys.readouterr().out


def test_cli_bad_image_path(capsys, tmp_path):
    bad = tmp_path / "not_an_image.jpg"
    bad.write_text("nope")
    assert main(["check", "--passport", str(bad)]) == 2


def test_console_output_survives_legacy_windows_code_page(monkeypatch):
    """Regression (Windows CI): printing Ukrainian/emoji to a cp1252 console crashed."""
    import io
    import sys

    from passcheck.cli import setup_console

    raw = io.BytesIO()
    legacy = io.TextIOWrapper(raw, encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", legacy)
    setup_console()
    print("✅ Прізвище — збігається")
    sys.stdout.flush()
    assert "Прізвище".encode() in raw.getvalue()
