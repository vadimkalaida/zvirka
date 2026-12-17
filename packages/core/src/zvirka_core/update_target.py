"""Offline half of the updater: what a program is, where downloads go, which model is installed.

Nothing here opens a socket, so it is safe to import at program start. The network code lives in
`zvirka_core.updater`, which only the update button imports.
"""

from __future__ import annotations

import shutil
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

REPO = "vadimkalaida/zvirka"


@dataclass(frozen=True)
class UpdateTarget:
    program: str  # installer prefix: "zvirka" or "rukopys"
    channel: str  # release channel: "passport" or "handwriting"
    version: str  # the running version
    model_files: tuple[str, ...] = ()  # AI model files that live in {app}\models («Рукопис»)


def manifest_urls(channel: str) -> tuple[str, str]:
    base = f"https://github.com/{REPO}/releases/download/{channel}-channel"
    return f"{base}/latest.json", f"{base}/latest.json.sig"


def parse_version(v: str) -> tuple[int, ...]:
    parts = v.split(".")
    if not all(p.isascii() and p.isdigit() for p in parts):
        raise ValueError(f"bad version: {v!r}")
    return tuple(int(p) for p in parts)


def install_dir() -> Path | None:
    """Folder of the installed program; None when running from source."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return None


def download_dir(program: str, version: str | None = None) -> Path:
    base = Path(tempfile.gettempdir()) / "zvirka-update" / program
    return base / version if version else base


def cleanup_downloads(program: str) -> None:
    shutil.rmtree(download_dir(program), ignore_errors=True)


def installed_model_id(app_dir: Path, model_files: tuple[str, ...]) -> str | None:
    models = app_dir / "models"
    id_file = models / "model_id.txt"
    if not id_file.is_file() or not all((models / f).is_file() for f in model_files):
        return None
    return id_file.read_text(encoding="utf-8").strip()
