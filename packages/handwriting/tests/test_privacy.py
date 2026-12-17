"""Privacy guarantees for «Рукопис», as for «Звірка»: offline, nothing left on disk, no client
text in logs. Saving the result is the only write, and only where the user chooses."""

import logging
import stat
import sys
import tempfile

import pytest

from rukopys import vlm
from rukopys.handwriting import recognize, recognize_ai

posix_only = pytest.mark.skipif(sys.platform == "win32", reason="fake runtime is a shell script")

# A stand-in for llama.cpp: records how it was started, prints a line of "recognized" text.
FAKE = """#!/bin/sh
printf '%s\\n' "$@" > "$FAKE_ARGS"
echo "offline_env=${LLAMA_ARG_OFFLINE:-}" >> "$FAKE_ARGS"
printf 'Прізвище: Іваненко\\n'
"""


@pytest.fixture
def watched_tmp(tmp_path, monkeypatch):
    """Point every temp-file location at an empty folder and work from another one."""
    watched = tmp_path / "watched_tmp"
    watched.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(watched))
    for var in ("TMPDIR", "TEMP", "TMP"):
        monkeypatch.setenv(var, str(watched))
    work = tmp_path / "cwd"
    work.mkdir()
    monkeypatch.chdir(work)
    return watched, work


@pytest.fixture
def fake_runtime(tmp_path, monkeypatch):
    bin_dir = tmp_path / "fake"
    bin_dir.mkdir()
    exe = bin_dir / "llama-mtmd-cli"
    exe.write_text(FAKE)
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    (bin_dir / "m.gguf").write_bytes(b"x")
    args = bin_dir / "args.txt"
    monkeypatch.setenv("FAKE_ARGS", str(args))
    return vlm.Runtime(exe, bin_dir / "m.gguf", bin_dir / "m.gguf"), args


def _sample(fixture_image):
    return [fixture_image("handwriting_sample.png")]


def _words(text):
    return {w for w in text.split() if len(w) >= 5}


def test_recognition_with_network_blocked(no_network, engine, fixture_image):
    assert recognize(engine, _sample(fixture_image)).text.strip()


def test_recognition_writes_no_files(engine, fixture_image, watched_tmp):
    watched, work = watched_tmp
    recognize(engine, _sample(fixture_image))
    assert not any(watched.iterdir()) and not any(work.iterdir())


def test_logs_contain_no_recognized_text(engine, fixture_image, caplog):
    caplog.set_level(logging.DEBUG)
    words = _words(recognize(engine, _sample(fixture_image)).text)
    assert words  # the sample does produce text to look for
    logged = " ".join(r.getMessage() for r in caplog.records)
    assert not [w for w in words if w in logged]


def test_no_http_client_libraries_loaded(engine, fixture_image):
    recognize(engine, _sample(fixture_image))
    for mod in ("requests", "httpx", "urllib3", "aiohttp"):
        assert mod not in sys.modules, f"{mod} imported — possible network code path"


@posix_only
def test_ai_mode_runs_offline_and_leaves_nothing_behind(
    no_network, engine, fixture_image, fake_runtime, watched_tmp, caplog
):
    runtime, args_file = fake_runtime
    watched, work = watched_tmp
    caplog.set_level(logging.DEBUG)
    result = recognize_ai(engine, _sample(fixture_image), runtime)
    assert "Іваненко" in result.text
    args = args_file.read_text(encoding="utf-8").splitlines()
    assert "--offline" in args and "offline_env=1" in args  # llama.cpp may not go online
    # The page image llama.cpp reads from is gone, and nothing else was written.
    assert not any(watched.iterdir()) and not any(work.iterdir())
    logged = " ".join(r.getMessage() for r in caplog.records)
    assert "Іваненко" not in logged


def test_check_and_window_never_load_update_code():
    """A check and an open window must never load the network code (only the button may)."""
    import subprocess

    code = (
        "import os, sys; os.environ['QT_QPA_PLATFORM']='offscreen';"
        "from rukopys.cli import main; main(['--self-test']);"
        "from PySide6.QtWidgets import QApplication; app=QApplication([]);"
        "from rukopys.ui.main_window import MainWindow; w=MainWindow(); w.show(); w.close();"
        "names=('zvirka_core.updater','zvirka_core.ui.update_dialog');"
        "bad=[m for m in names if m in sys.modules];"
        "print('LOADED', bad)"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=900)
    assert "LOADED []" in out.stdout, out.stdout + out.stderr
