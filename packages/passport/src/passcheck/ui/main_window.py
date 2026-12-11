"""Main window (Ukrainian): start screen («хаб») + tools — passport check, handwriting."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from PySide6.QtGui import QColor, QIcon, QKeySequence, QPalette, QShortcut
from PySide6.QtWidgets import QApplication, QMainWindow, QMessageBox, QStackedWidget

from rukopys.ui.handwriting_page import HandwritingPage  # temporary: hub removed in the next step
from zvirka_core.resources import bundled
from zvirka_core.ui.engine_loader import EngineLoader

from .. import strings_uk as S
from .home_page import HomePage
from .passport_page import PassportPage

STYLE = """
QWidget { font-size: 14px; }
QGroupBox { font-weight: 600; font-size: 15px; margin-top: 10px; }
QFrame#ImageZone { border: 2px dashed #9aa4b2; border-radius: 10px; background: #f7f9fc; }
QFrame#ImageZone[active="true"] { border: 3px solid #2f6fdf; background: #eef4ff; }
QLabel#ZoneHint { color: #5b6573; font-size: 14px; padding: 16px; }
QLabel#PasteBadge { color: #2f6fdf; font-weight: 600; }
QPushButton#CheckButton { font-size: 17px; font-weight: 700; padding: 10px 28px;
    background: #2f6fdf; color: white; border-radius: 8px; }
QPushButton#CheckButton:disabled { background: #b8c4d8; }
QPushButton#NewClientButton { font-size: 15px; padding: 10px 18px; }
QPushButton#DeepScanButton { font-size: 14px; padding: 8px 14px; color: #1f4aa0;
    border: 1px solid #9db5e6; border-radius: 7px; background: #f2f6fd; }
QPushButton#DeepScanButton:disabled { color: #9aa4b2; border-color: #d5dbe5; }
QLabel#OfflineNote { color: #5b6573; font-size: 12px; }
QLabel#HubTitle { font-size: 34px; font-weight: 800; color: #1f4aa0; }
QLabel#HubSubtitle { font-size: 15px; color: #5b6573; }
QPushButton#HubTile { font-size: 17px; text-align: center; padding: 18px; color: #1a1a1a;
    border: 2px solid #c9d6ef; border-radius: 16px; background: #f5f8fe; }
QPushButton#HubTile:hover { border-color: #2f6fdf; background: #eaf1ff; }
QPushButton#BackButton { font-size: 14px; padding: 6px 12px; }
QLabel#PageTitle { font-size: 18px; font-weight: 700; color: #1f4aa0; }
"""


class MainWindow(QMainWindow):
    """Hub window: start screen + tool pages, one shared OCR engine."""

    def __init__(self, engine=None):
        super().__init__()
        self.setWindowTitle(S.APP_TITLE)
        self.resize(1320, 900)
        self.engine = engine
        self._loader: EngineLoader | None = None

        self.home = HomePage(str(icon_path()))
        self.passport = PassportPage(engine)
        self.handwriting = HandwritingPage(engine)
        self.stack = QStackedWidget()
        for page in (self.home, self.passport, self.handwriting):
            self.stack.addWidget(page)
        self.setCentralWidget(self.stack)

        self.home.open_passport.connect(self.show_passport)
        self.home.open_handwriting.connect(self.show_handwriting)
        self.passport.back_requested.connect(self.show_home)
        self.handwriting.back_requested.connect(self.show_home)

        paste = QShortcut(QKeySequence.StandardKey.Paste, self)
        paste.activated.connect(self._paste)

        if self.engine is None:
            self._loader = EngineLoader(self)
            self._loader.loaded.connect(self._engine_ready)
            self._loader.failed.connect(self._engine_failed)
            self._loader.start()

    # ---------------------------------------------------------------- navigation

    def show_home(self) -> None:
        self.stack.setCurrentWidget(self.home)
        self.setWindowTitle(S.APP_TITLE)

    def show_passport(self) -> None:
        self.stack.setCurrentWidget(self.passport)
        self.setWindowTitle(f"{S.APP_NAME} — {S.TOOL_PASSPORT_TITLE}")

    def show_handwriting(self) -> None:
        self.stack.setCurrentWidget(self.handwriting)
        self.setWindowTitle(f"{S.APP_NAME} — {S.TOOL_HANDWRITING_TITLE}")

    def _paste(self) -> None:
        page = self.stack.currentWidget()
        if hasattr(page, "paste_from_clipboard"):
            page.paste_from_clipboard()

    # ---------------------------------------------------------------- engine

    def _engine_ready(self, engine) -> None:
        self.engine = engine
        self.passport.set_engine(engine)
        self.handwriting.set_engine(engine)

    def _engine_failed(self, message: str) -> None:
        QMessageBox.critical(self, S.APP_NAME, f"{S.ERROR_UNEXPECTED}\n\n{message}")

    def closeEvent(self, event):  # noqa: N802
        self.passport.wait_for_worker()
        self.handwriting.wait_for_worker()
        if self._loader is not None:
            self._loader.wait(5000)
        super().closeEvent(event)


def _light_palette(app: QApplication) -> None:
    """Fixed light palette so result colors stay readable regardless of OS dark mode."""
    app.setStyle("Fusion")
    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, QColor("#ffffff"))
    pal.setColor(QPalette.ColorRole.WindowText, QColor("#1a1a1a"))
    pal.setColor(QPalette.ColorRole.Base, QColor("#ffffff"))
    pal.setColor(QPalette.ColorRole.AlternateBase, QColor("#f3f5f8"))
    pal.setColor(QPalette.ColorRole.Text, QColor("#1a1a1a"))
    pal.setColor(QPalette.ColorRole.Button, QColor("#eef1f5"))
    pal.setColor(QPalette.ColorRole.ButtonText, QColor("#1a1a1a"))
    pal.setColor(QPalette.ColorRole.PlaceholderText, QColor("#7a8494"))
    app.setPalette(pal)
    app.setStyleSheet(STYLE)


def icon_path() -> Path:
    return bundled("passcheck", "ui", "assets", "icon.png")


def run_gui() -> int:
    logging.basicConfig(level=logging.WARNING)
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName(S.APP_NAME)
    app.setWindowIcon(QIcon(str(icon_path())))
    _light_palette(app)
    win = MainWindow()
    win.show()
    return app.exec()
