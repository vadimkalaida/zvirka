"""Offline AI handwriting reader: a local vision-language model (Qwen3-VL-4B) via llama.cpp.

Everything runs on this computer:
  * the model files are bundled with the app (never downloaded at runtime);
  * llama.cpp is started with --offline, which prevents any network access;
  * the page image is written to a private temporary folder only for the duration of the run
    (llama.cpp reads images from a file) and deleted immediately afterwards.

Speed: ~100 s per page measured on 4 CPU threads (~2-4 min on a typical 4-core PC), so
text is streamed back as it is produced.
"""

from __future__ import annotations

import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from zvirka_core.imaging import crop_to_text
from zvirka_core.resources import bundled

MODEL_FILE = "Qwen3VL-4B-Instruct-Q4_K_M.gguf"
MMPROJ_FILE = "mmproj-Qwen3VL-4B-Instruct-Q8_0.gguf"
TARGET_PIXELS = 1_000_000  # accuracy vs speed sweet spot (measured on real forms)
MAX_UPSCALE = 3.0
TIMEOUT_S = 25 * 60

PROMPT = (
    "Перепиши весь рукописний текст з цього зображення точно так, як він написаний, рядок за "
    "рядком. Це анкета, заповнена від руки, переважно українською мовою; короткі відповіді "
    "зазвичай «Так» або «Ні». Окремі слова можуть бути англійською чи німецькою — залиш їх "
    "мовою оригіналу. Не перекладай жодних слів (назви міст, країн і земель залиш так, як "
    "написано), не виправляй і нічого не додавай. Усі цифри переписуй дуже уважно, по одній. "
    "Виведи лише сам текст."
)


@dataclass(frozen=True)
class Runtime:
    binary: Path
    model: Path
    mmproj: Path


def _frozen() -> bool:
    return getattr(sys, "frozen", False) or getattr(sys, "_MEIPASS", None) is not None


def _model_dirs() -> list[Path]:
    """Folders that may hold the two model files. The built app keeps them next to its exe, in
    {app}\\models, so a program-only update (which replaces _internal) leaves them alone."""
    dirs: list[Path] = []
    if _frozen():
        dirs.append(Path(sys.executable).parent / "models")
    env = os.environ.get("ZVIRKA_VLM_DIR")
    if env:
        dirs += [Path(env) / "models", Path(env)]
    if not _frozen():  # development only: the built app's own path may be as short as D:\\Rukopys
        package_root = Path(__file__).resolve().parents[2]  # packages/handwriting
        dev = package_root.parents[1] / ".models"
        dirs += [package_root / "packaging" / "vlm" / "models", dev / "models", dev]
    return dirs


def _runtime_dirs() -> list[Path]:
    """Folders that may hold the llama.cpp binary (small, part of the program: in the bundle)."""
    dirs: list[Path] = []
    if _frozen():
        dirs.append(bundled("rukopys", "vlm", "bin"))
    env = os.environ.get("ZVIRKA_VLM_DIR")
    if env:
        dirs.append(Path(env) / "bin")
    if not _frozen():
        dirs.append(Path(__file__).resolve().parents[2] / "packaging" / "vlm" / "bin")
    return dirs


def locate() -> Runtime | None:
    """Find the AI model + llama.cpp binary; None if the AI mode isn't installed."""
    exe = "llama-mtmd-cli.exe" if sys.platform == "win32" else "llama-mtmd-cli"
    found = next(
        (
            (d / MODEL_FILE, d / MMPROJ_FILE)
            for d in _model_dirs()
            if (d / MODEL_FILE).is_file() and (d / MMPROJ_FILE).is_file()
        ),
        None,
    )
    if found is None:
        return None
    binary = next((d / exe for d in _runtime_dirs() if (d / exe).is_file()), None)
    if binary is None:
        on_path = shutil.which(exe)  # development: Homebrew / PATH
        if not on_path:
            return None
        binary = Path(on_path)
    return Runtime(binary, *found)


def prepare(image: np.ndarray, ocr_lines=None) -> np.ndarray:
    """Crop to the text and scale to ~1 megapixel (small photos up, big photos down)."""
    if ocr_lines:
        cropped = crop_to_text(image, ocr_lines, margin=0.04)
        if cropped is not None:
            image = cropped
    h, w = image.shape[:2]
    scale = min((TARGET_PIXELS / (h * w)) ** 0.5, MAX_UPSCALE)
    if abs(scale - 1) < 0.1:
        return image
    interp = cv2.INTER_CUBIC if scale > 1 else cv2.INTER_AREA
    return cv2.resize(image, (int(w * scale), int(h * scale)), interpolation=interp)


class Cancelled(Exception):
    pass


class CrashedError(RuntimeError):
    """llama.cpp exited abnormally without producing any text."""


def transcribe(
    runtime: Runtime,
    image: np.ndarray,
    on_text: Callable[[str], None] | None = None,
    cancel: threading.Event | None = None,
    threads: int | None = None,
) -> str:
    """Run the model on one (prepared) page image; returns the transcribed text.

    A crash that produced no text is retried once (the Windows build crashes now and then).
    """
    try:
        return _transcribe_once(runtime, image, on_text, cancel, threads)
    except CrashedError:
        if cancel is not None and cancel.is_set():
            raise Cancelled from None
        return _transcribe_once(runtime, image, on_text, cancel, threads)


def _transcribe_once(runtime, image, on_text, cancel, threads) -> str:
    tmp = Path(tempfile.mkdtemp(prefix="zvirka-"))
    try:
        img_path = tmp / "page.png"
        cv2.imwrite(str(img_path), image)
        cmd = [
            str(runtime.binary), "-m", str(runtime.model), "--mmproj", str(runtime.mmproj),
            "--image", str(img_path), "-p", PROMPT, "--temp", "0", "-n", "1200",
            "--offline", "--no-warmup", "-t", str(threads or max(1, os.cpu_count() or 4)),
        ]  # fmt: skip
        if os.environ.get("ZVIRKA_VLM_CPU_ONLY") == "1":  # testing: mimic a CPU-only PC
            cmd += ["-ngl", "0", "--no-mmproj-offload"]
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=flags,
            env={**os.environ, "LLAMA_ARG_OFFLINE": "1"},
        )  # fmt: skip
        # Read output on a helper thread so cancel/timeout work even while the model is silent
        # (it prints nothing for the first 30-60 s while it analyses the image).
        chunks: list[bytes] = []
        q: queue.Queue[bytes | None] = queue.Queue()
        assert proc.stdout is not None
        stdout = proc.stdout

        def pump() -> None:
            read = stdout.read1 if hasattr(stdout, "read1") else stdout.read
            while data := read(256):
                q.put(data)
            q.put(None)

        threading.Thread(target=pump, daemon=True).start()
        started = time.monotonic()
        try:
            while True:
                if cancel is not None and cancel.is_set():
                    raise Cancelled
                if time.monotonic() - started > TIMEOUT_S:
                    raise TimeoutError("AI recognition took too long")
                try:
                    data = q.get(timeout=0.2)
                except queue.Empty:
                    continue
                if data is None:
                    break
                chunks.append(data)
                if on_text is not None:
                    on_text(b"".join(chunks).decode("utf-8", errors="ignore"))
        except BaseException:
            proc.kill()
            proc.wait()
            raise
        proc.wait()
        text = clean_output(b"".join(chunks).decode("utf-8", errors="replace"))
        # The Windows build of llama.cpp occasionally crashes while shutting down (heap
        # corruption, 0xC0000374) after the whole text was printed. Keep what it produced; a
        # crash with no text at all is a real failure.
        if proc.returncode != 0 and not text.strip():
            raise CrashedError(f"llama.cpp exited with code {proc.returncode}")
        return text
    finally:
        shutil.rmtree(tmp, ignore_errors=True)  # never leave the client's page on disk


def clean_output(text: str) -> str:
    lines = [ln.rstrip() for ln in text.replace("\r", "").split("\n")]
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    out: list[str] = []
    for ln in lines:  # collapse runs of blank lines to one (paragraph break)
        if not ln.strip() and out and not out[-1].strip():
            continue
        out.append(ln)
    return "\n".join(out)
