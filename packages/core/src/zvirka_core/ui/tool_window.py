"""A program's main window: one tool page, the OCR engine warming up in the background."""

from __future__ import annotations

from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QMainWindow, QMessageBox, QWidget

from .. import strings_uk as S
from .engine_loader import EngineLoader


class ToolWindow(QMainWindow):
    """Hosts `page`, which provides set_engine(), paste_from_clipboard() and wait_for_worker()."""

    def __init__(self, page: QWidget, title: str, engine=None):
        super().__init__()
        self.setWindowTitle(title)
        self.resize(1320, 900)
        self.page = page
        self.engine = engine
        self._loader: EngineLoader | None = None
        self.setCentralWidget(page)

        paste = QShortcut(QKeySequence.StandardKey.Paste, self)
        paste.activated.connect(self._paste)

        if self.engine is None:
            self._loader = EngineLoader(self)
            self._loader.loaded.connect(self._engine_ready)
            self._loader.failed.connect(self._engine_failed)
            self._loader.start()

    def _paste(self) -> None:
        self.page.paste_from_clipboard()

    def _engine_ready(self, engine) -> None:
        self.engine = engine
        self.page.set_engine(engine)

    def _engine_failed(self, message: str) -> None:
        QMessageBox.critical(
            self, QApplication.applicationName(), f"{S.ERROR_UNEXPECTED}\n\n{message}"
        )

    def closeEvent(self, event):  # noqa: N802
        self.page.wait_for_worker()
        if self._loader is not None:
            self._loader.wait(5000)
        super().closeEvent(event)
