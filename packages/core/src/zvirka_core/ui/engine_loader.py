"""Background OCR engine warm-up (keeps the window responsive)."""

from __future__ import annotations

import logging

from PySide6.QtCore import QThread, Signal

log = logging.getLogger(__name__)


class EngineLoader(QThread):
    loaded = Signal(object)
    failed = Signal(str)

    def run(self) -> None:
        try:
            from zvirka_core.ocr.engine import OcrEngine

            self.loaded.emit(OcrEngine())
        except Exception as exc:  # surface any startup problem to the UI
            log.warning("OCR engine failed to load: %s", type(exc).__name__)
            self.failed.emit(str(exc))
