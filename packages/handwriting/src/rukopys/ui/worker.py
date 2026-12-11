"""Background handwriting recognition (keeps the window responsive)."""

from __future__ import annotations

import logging

from PySide6.QtCore import QThread, Signal

log = logging.getLogger(__name__)


class HandwritingWorker(QThread):
    finished_ok = Signal(object)
    failed = Signal(str)
    cancelled = Signal()
    progress = Signal(int, int, str)  # page index, page count, text so far (AI mode)

    def __init__(self, engine, images, spellfix=True, ai_runtime=None, parent=None):
        super().__init__(parent)
        import threading

        self._args = (engine, list(images), spellfix, ai_runtime)
        self.cancel_event = threading.Event()

    def run(self) -> None:
        from ..handwriting import recognize, recognize_ai
        from ..vlm import Cancelled

        engine, images, spellfix, ai_runtime = self._args
        try:
            if ai_runtime is None:
                result = recognize(engine, images, spellfix=spellfix)
            else:
                result = recognize_ai(
                    engine, images, ai_runtime,
                    on_progress=lambda i, n, t: self.progress.emit(i, n, t),
                    cancel=self.cancel_event, spellfix=spellfix,
                )  # fmt: skip
            self.finished_ok.emit(result)
        except Cancelled:
            self.cancelled.emit()
        except Exception as exc:
            log.warning("handwriting recognition failed: %s", type(exc).__name__)
            self.failed.emit(type(exc).__name__)
        finally:
            self._args = None
