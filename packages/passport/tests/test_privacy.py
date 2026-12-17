"""Privacy guarantees: offline (R16), no persistence, no client data in logs (R17)."""

import logging
import sys
import tempfile
from datetime import date
from pathlib import Path

from passcheck.pipeline import run_check

FIXTURES = Path(__file__).parent / "fixtures"
TODAY = date(2026, 11, 30)


def _run(engine, fixture_image):
    text = (FIXTURES / "ds160_specimen_paste.txt").read_text("utf-8")
    return run_check(engine, fixture_image("ua_passport_specimen.jpg"), (), text, today=TODAY)


def test_full_check_with_network_blocked(no_network, engine, fixture_image):  # covers AE7
    assert _run(engine, fixture_image).rows


def test_check_writes_no_files(engine, fixture_image, tmp_path, monkeypatch):
    watched = tmp_path / "watched_tmp"
    watched.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(watched))
    monkeypatch.setenv("TMPDIR", str(watched))
    monkeypatch.setenv("TEMP", str(watched))
    monkeypatch.setenv("TMP", str(watched))
    monkeypatch.chdir(tmp_path)
    before = set(tmp_path.rglob("*"))
    _run(engine, fixture_image)
    assert set(tmp_path.rglob("*")) == before


def test_logs_contain_no_client_data(engine, fixture_image, caplog):
    caplog.set_level(logging.DEBUG)
    _run(engine, fixture_image)
    joined = " ".join(r.getMessage() for r in caplog.records)
    for value in ("TKACHENKO", "MARIANA", "XX000000", "ТКАЧЕНКО", "1991"):
        assert value not in joined


def test_no_http_client_libraries_loaded(engine, fixture_image):
    _run(engine, fixture_image)
    for mod in ("requests", "httpx", "urllib3", "aiohttp"):
        assert mod not in sys.modules, f"{mod} imported — possible network code path"


def test_check_and_window_never_load_update_code():
    """A check and an open window must never load the network code (only the button may)."""
    import subprocess

    code = (
        "import os, sys; os.environ['QT_QPA_PLATFORM']='offscreen';"
        "from passcheck.cli import main; main(['--self-test']);"
        "from PySide6.QtWidgets import QApplication; app=QApplication([]);"
        "from passcheck.ui.main_window import MainWindow; w=MainWindow(); w.show(); w.close();"
        "names=('zvirka_core.updater','zvirka_core.ui.update_dialog');"
        "bad=[m for m in names if m in sys.modules];"
        "print('LOADED', bad)"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=900)
    assert "LOADED []" in out.stdout, out.stdout + out.stderr
