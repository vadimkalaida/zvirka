"""AI handwriting mode: runtime discovery, image prep, streaming/cancel/cleanup, AI+OCR merge."""

import os
import stat
import sys
import threading
from pathlib import Path

import numpy as np
import pytest

from rukopys import vlm
from rukopys.handwriting import ALT_OPEN, PageText, TextRow, merge_ai_with_ocr
from zvirka_core.ocr.engine import OcrLine

posix_only = pytest.mark.skipif(sys.platform == "win32", reason="fake runtime is a shell script")


# ------------------------------------------------------------------ merge (no model needed)


def page(*rows):
    return PageText(paragraphs=[[TextRow(t, c, c < 0.75) for t, c in rows]])


def test_numbers_both_engines_agree_not_flagged():
    m = merge_ai_with_ocr("Телефон 380501234567", page(("Teлeфoн 380501234567", 0.95)))
    r = m.paragraphs[0][0]
    assert r.text == "Телефон 380501234567" and not r.uncertain


def test_number_disagreement_shows_both_versions():
    m = merge_ai_with_ocr("+4915112345698", page(("+4915112345678", 0.97)))
    r = m.paragraphs[0][0]
    assert r.text == f"+4915112345698 {ALT_OPEN}+4915112345678?]" and r.uncertain


def test_email_disagreement_shows_both_versions():
    m = merge_ai_with_ocr("olenna.ivanko@ukr.net", page(("olena.ivanko@ukr.net", 0.94)))
    assert "olena.ivanko@ukr.net" in m.paragraphs[0][0].text


def test_low_confidence_ocr_does_not_offer_alternative_but_flags():
    m = merge_ai_with_ocr("+4915112345698", page(("+491511234", 0.5)))
    r = m.paragraphs[0][0]
    assert ALT_OPEN not in r.text and r.uncertain


def test_repeated_value_matched_to_nearest_occurrence():
    rows = page(("380501234560", 0.94), ("olena@ukr.net", 0.94), ("Так", 0.6),
                ("380501234567", 1.0))  # fmt: skip
    m = merge_ai_with_ocr("380501234567\nolena@ukr.net\nТак\n380501234567", rows)
    texts = [r.text for r in m.paragraphs[0]]
    assert texts[1] == "olena@ukr.net"  # email line matched its own row, not skipped


def test_unknown_word_flagged_known_line_not():
    m = merge_ai_with_ocr("Українка\nКривавська обл.", page(("Ураікα", 0.3), ("Tomabcha", 0.5)))
    flags = [r.uncertain for r in m.paragraphs[0]]
    assert flags == [False, True]


def test_blank_ai_lines_become_paragraph_breaks():
    m = merge_ai_with_ocr("Так\n\nНі", page(("Так", 0.9), ("Ні", 0.9)))
    assert m.text == "Так\n\nНі"


# ------------------------------------------------------------------ image prep & output


def test_prepare_scales_to_about_one_megapixel():
    small = np.full((500, 300, 3), 255, np.uint8)
    big = np.full((3000, 4000, 3), 255, np.uint8)
    for img in (small, big):
        h, w = vlm.prepare(img).shape[:2]
        assert 0.4e6 < h * w < 1.1e6


def test_prepare_crops_to_text():
    img = np.full((2000, 2000, 3), 255, np.uint8)
    lines = [OcrLine("x", (100, 100, 600, 200), 0.9)]
    h, w = vlm.prepare(img, lines).shape[:2]
    assert w / h > 3  # cropped to the wide text strip, then scaled


def test_clean_output():
    assert vlm.clean_output("\n\n Так \n\n\n\nНі\n\n") == " Так\n\nНі"


# ------------------------------------------------------------------ runtime (fake llama.cpp)


FAKE = r"""#!/bin/sh
case " $* " in *" --offline "*) ;; *) echo "MISSING --offline" ; exit 3 ;; esac
img=""
while [ $# -gt 0 ]; do [ "$1" = "--image" ] && img="$2"; shift; done
[ -f "$img" ] || { echo "no image"; exit 4; }
echo "$img" > "$FAKE_SEEN"
echo run >> "$FAKE_SEEN.runs"
if [ -n "${FAKE_CRASH_SILENT:-}" ] && [ ! -f "$FAKE_CRASH_SILENT" ]; then
  [ -n "${FAKE_CRASH_ALWAYS:-}" ] || touch "$FAKE_CRASH_SILENT"
  exit 134  # crashed before printing anything
fi
printf 'Прізвище: Іваненко\n'; sleep 0.2; printf 'Так\n'; sleep "${FAKE_SLEEP:-0}"
exit "${FAKE_EXIT:-0}"
"""


@pytest.fixture
def fake_runtime(tmp_path, monkeypatch):
    exe = tmp_path / "llama-mtmd-cli"
    exe.write_text(FAKE)
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    (tmp_path / "m.gguf").write_bytes(b"x")
    monkeypatch.setenv("FAKE_SEEN", str(tmp_path / "seen.txt"))
    return vlm.Runtime(exe, tmp_path / "m.gguf", tmp_path / "m.gguf"), tmp_path


@posix_only
def test_transcribe_streams_passes_offline_and_deletes_temp_image(fake_runtime):
    runtime, tmp = fake_runtime
    partial = []
    text = vlm.transcribe(runtime, np.full((100, 100, 3), 255, np.uint8), on_text=partial.append)
    assert text == "Прізвище: Іваненко\nТак"
    assert partial and partial[0].startswith("Прізвище")
    seen = Path((tmp / "seen.txt").read_text().strip())
    assert not seen.exists() and not seen.parent.exists()  # client page never left on disk


@posix_only
def test_transcribe_cancel(fake_runtime, monkeypatch):
    runtime, tmp = fake_runtime
    monkeypatch.setenv("FAKE_SLEEP", "30")
    cancel = threading.Event()
    timer = threading.Timer(0.5, cancel.set)
    timer.start()
    with pytest.raises(vlm.Cancelled):
        vlm.transcribe(runtime, np.full((50, 50, 3), 255, np.uint8), cancel=cancel)
    seen = Path((tmp / "seen.txt").read_text().strip())
    assert not seen.parent.exists()


@posix_only
def test_crash_after_full_text_keeps_the_text(fake_runtime, monkeypatch):
    # Windows llama.cpp sometimes dies with heap corruption while shutting down
    runtime, tmp = fake_runtime
    monkeypatch.setenv("FAKE_EXIT", "134")
    assert vlm.transcribe(runtime, np.full((50, 50, 3), 255, np.uint8)) == "Прізвище: Іваненко\nТак"


@posix_only
def test_crash_without_text_is_retried_once(fake_runtime, monkeypatch):
    runtime, tmp = fake_runtime
    monkeypatch.setenv("FAKE_CRASH_SILENT", str(tmp / "crashed"))
    assert vlm.transcribe(runtime, np.full((50, 50, 3), 255, np.uint8)) == "Прізвище: Іваненко\nТак"
    assert (tmp / "seen.txt.runs").read_text().count("run") == 2
    assert not Path((tmp / "seen.txt").read_text().strip()).parent.exists()


@posix_only
def test_repeated_crash_without_text_is_an_error(fake_runtime, monkeypatch):
    runtime, tmp = fake_runtime
    monkeypatch.setenv("FAKE_CRASH_SILENT", str(tmp / "crashed"))
    monkeypatch.setenv("FAKE_CRASH_ALWAYS", "1")
    with pytest.raises(vlm.CrashedError):
        vlm.transcribe(runtime, np.full((50, 50, 3), 255, np.uint8))
    assert (tmp / "seen.txt.runs").read_text().count("run") == 2


def test_locate_returns_none_without_model(tmp_path, monkeypatch):
    monkeypatch.setattr(vlm, "_model_dirs", lambda: [tmp_path])
    assert vlm.locate() is None


# ------------------------------------------------------------------ real model (opt-in, slow)


@pytest.mark.skipif(os.environ.get("ZVIRKA_TEST_AI") != "1", reason="set ZVIRKA_TEST_AI=1")
def test_real_model_reads_handwriting_sample(engine, fixture_image):
    from rukopys.handwriting import recognize_ai

    runtime = vlm.locate()
    assert runtime is not None
    result = recognize_ai(engine, [fixture_image("handwriting_sample.png")], runtime)
    assert "Шевченка" in result.text and "Київ" in result.text


def test_dev_model_folder_is_where_the_fetch_script_writes(monkeypatch):
    from pathlib import Path

    monkeypatch.delattr("sys._MEIPASS", raising=False)
    monkeypatch.delenv("ZVIRKA_VLM_DIR", raising=False)
    package_root = Path(vlm.__file__).resolve().parents[2]  # packages/handwriting
    assert package_root / "packaging" / "vlm" / "models" in vlm._model_dirs()


def _frozen_app(monkeypatch, tmp_path, *, with_models=True):
    app = tmp_path / "Rukopys"
    meipass = app / "_internal"
    if with_models:
        (app / "models").mkdir(parents=True)
        for f in (vlm.MODEL_FILE, vlm.MMPROJ_FILE):
            (app / "models" / f).write_bytes(b"x")
    exe_name = "llama-mtmd-cli.exe" if sys.platform == "win32" else "llama-mtmd-cli"
    exe = meipass / "rukopys" / "vlm" / "bin" / exe_name
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"x")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(meipass), raising=False)
    monkeypatch.setattr(sys, "executable", str(app / "Rukopys.exe"))
    monkeypatch.delenv("ZVIRKA_VLM_DIR", raising=False)
    return app, exe


def test_built_app_finds_model_next_to_the_exe_and_runtime_in_the_bundle(monkeypatch, tmp_path):
    app, exe = _frozen_app(monkeypatch, tmp_path)
    rt = vlm.locate()
    assert rt.model == app / "models" / vlm.MODEL_FILE
    assert rt.mmproj == app / "models" / vlm.MMPROJ_FILE
    assert rt.binary == exe


def test_built_app_without_models_folder_has_no_ai(monkeypatch, tmp_path):
    _frozen_app(monkeypatch, tmp_path, with_models=False)
    monkeypatch.setattr(vlm.shutil, "which", lambda name: None)
    assert vlm.locate() is None


def test_built_app_installed_right_under_a_drive_root_finds_its_model(monkeypatch, tmp_path):
    # Installed to D:\Rukopys: the module sits at D:\Rukopys\_internal\rukopys\vlm.pyc, too
    # shallow for the development folders' parents[...] lookups: none of them may be used.
    _frozen_app(monkeypatch, tmp_path)
    monkeypatch.setattr(vlm, "__file__", str(Path("/Rukopys/_internal/rukopys/vlm.pyc")))
    assert vlm.locate() is not None
