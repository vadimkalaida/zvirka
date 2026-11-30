"""Main window (Ukrainian). Implements flow F1: add DS-160 + passport -> check -> results."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QKeySequence, QPalette, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .. import strings_uk as S
from .input_zone import ImageZone
from .results_view import ResultsView
from .worker import CheckWorker, EngineLoader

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
"""


class MainWindow(QMainWindow):
    def __init__(self, engine=None):
        super().__init__()
        self.setWindowTitle(S.APP_TITLE)
        self.resize(1320, 900)
        self.engine = engine
        self._worker: CheckWorker | None = None
        self._running_deep = False
        self._loader: EngineLoader | None = None

        # --- DS-160 zone (screenshots tab + pasted text tab)
        self.ds_zone = ImageZone(S.DS160_ZONE_HINT, multi=True, thumb_size=QSize(220, 190))
        self.ds_text = QPlainTextEdit()
        self.ds_text.setPlaceholderText(S.DS160_TEXT_PLACEHOLDER)
        self.ds_tabs = QTabWidget()
        self.ds_tabs.addTab(self.ds_zone, S.DS160_IMAGES_TAB)
        self.ds_tabs.addTab(self.ds_text, S.DS160_TEXT_TAB)
        ds_box = QGroupBox(S.DS160_ZONE_TITLE)
        QVBoxLayout(ds_box).addWidget(self.ds_tabs)

        # --- passport zone (single image)
        self.pp_zone = ImageZone(S.PASSPORT_ZONE_HINT, multi=False, thumb_size=QSize(460, 300))
        self.deep_btn = QPushButton(S.DEEP_SCAN_BUTTON)
        self.deep_btn.setObjectName("DeepScanButton")
        self.deep_btn.setToolTip(S.DEEP_SCAN_TOOLTIP)
        self.deep_btn.clicked.connect(lambda: self.run_check(deep=True))
        pp_box = QGroupBox(S.PASSPORT_ZONE_TITLE)
        pp_layout = QVBoxLayout(pp_box)
        pp_layout.addWidget(self.pp_zone, 1)
        pp_layout.addWidget(self.deep_btn)

        inputs = QSplitter(Qt.Orientation.Horizontal)
        inputs.addWidget(ds_box)
        inputs.addWidget(pp_box)
        inputs.setSizes([620, 620])

        # --- buttons
        self.check_btn = QPushButton(S.CHECK_BUTTON_LOADING)
        self.check_btn.setObjectName("CheckButton")
        self.check_btn.clicked.connect(self.run_check)
        self.new_btn = QPushButton(S.NEW_CLIENT_BUTTON)
        self.new_btn.setObjectName("NewClientButton")
        self.new_btn.clicked.connect(self.new_client)
        note = QLabel(f"🔒 {S.OFFLINE_NOTE}")
        note.setObjectName("OfflineNote")
        buttons = QHBoxLayout()
        buttons.addWidget(self.check_btn)
        buttons.addWidget(self.new_btn)
        buttons.addStretch(1)
        buttons.addWidget(note)

        self.results = ResultsView()

        split = QSplitter(Qt.Orientation.Vertical)
        split.addWidget(inputs)
        bottom = QWidget()
        bl = QVBoxLayout(bottom)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.addLayout(buttons)
        bl.addWidget(self.results, 1)
        split.addWidget(bottom)
        split.setSizes([380, 520])
        self.setCentralWidget(split)

        # --- paste routing: last clicked zone gets Ctrl/Cmd+V
        self._active_zone: ImageZone | None = None
        for zone in (self.ds_zone, self.pp_zone):
            zone.activated.connect(self.set_active_zone)
            zone.changed.connect(self._update_button)
        self.ds_text.textChanged.connect(self._update_button)
        self.set_active_zone(self.ds_zone)
        paste = QShortcut(QKeySequence.StandardKey.Paste, self)
        paste.activated.connect(self.paste_from_clipboard)

        if self.engine is None:
            self._loader = EngineLoader(self)
            self._loader.loaded.connect(self._engine_ready)
            self._loader.failed.connect(self._engine_failed)
            self._loader.start()
        self._update_button()

    # ---------------------------------------------------------------- paste routing

    def set_active_zone(self, zone: ImageZone) -> None:
        self._active_zone = zone
        for z in (self.ds_zone, self.pp_zone):
            z.set_active(z is zone)
        if zone is self.ds_zone:
            self.ds_tabs.setCurrentWidget(self.ds_zone)

    def paste_from_clipboard(self) -> None:
        md = QGuiApplication.clipboard().mimeData()
        zone = self._active_zone or self.ds_zone
        if md.hasImage():
            zone.paste_qimage(QGuiApplication.clipboard().image())
        elif md.hasUrls():
            zone.add_paths([u.toLocalFile() for u in md.urls() if u.isLocalFile()])
        elif md.hasText() and zone is self.ds_zone:
            self.ds_tabs.setCurrentWidget(self.ds_text)
            self.ds_text.setPlainText(md.text())

    # ---------------------------------------------------------------- engine / check

    def _engine_ready(self, engine) -> None:
        self.engine = engine
        self._update_button()

    def _engine_failed(self, message: str) -> None:
        self.check_btn.setText(S.CHECK_BUTTON)
        QMessageBox.critical(self, S.APP_NAME, f"{S.ERROR_UNEXPECTED}\n\n{message}")

    def _has_inputs(self) -> bool:
        has_ds = bool(self.ds_zone.images) or bool(self.ds_text.toPlainText().strip())
        return has_ds and bool(self.pp_zone.images)

    def _update_button(self) -> None:
        running = self._worker is not None
        if self.engine is None:
            self.check_btn.setText(S.CHECK_BUTTON_LOADING)
        elif running and not self._running_deep:
            self.check_btn.setText(S.CHECK_BUTTON_RUNNING)
        else:
            self.check_btn.setText(S.CHECK_BUTTON)
        ready = self.engine is not None and not running and self._has_inputs()
        self.check_btn.setEnabled(ready)
        self.deep_btn.setEnabled(ready)
        self.deep_btn.setText(
            S.DEEP_SCAN_RUNNING if running and self._running_deep else S.DEEP_SCAN_BUTTON
        )

    def run_check(self, deep: bool = False) -> None:
        if not self.check_btn.isEnabled():
            return
        self.results.clear()
        self._running_deep = deep
        self._worker = CheckWorker(
            self.engine,
            self.pp_zone.images[0],
            self.ds_zone.images,
            self.ds_text.toPlainText(),
            deep=deep,
        )
        self._worker.finished_ok.connect(self._show_result)
        self._worker.failed.connect(self._check_failed)
        self._worker.finished.connect(self._worker_done)
        self._update_button()
        self._worker.start()

    def _show_result(self, result) -> None:
        self.results.show_result(result)

    def _check_failed(self, error_type: str) -> None:
        QMessageBox.warning(self, S.APP_NAME, f"{S.ERROR_UNEXPECTED} ({error_type})")

    def _worker_done(self) -> None:
        if self._worker is not None:
            self._worker.deleteLater()
        self._worker = None
        self._update_button()

    def new_client(self) -> None:
        """Forget everything about the current client (R17)."""
        self.ds_zone.clear()
        self.pp_zone.clear()
        self.ds_text.clear()
        self.results.clear()
        self.set_active_zone(self.ds_zone)
        self._update_button()

    def closeEvent(self, event):  # noqa: N802
        for t in (self._worker, self._loader):
            if t is not None:
                t.wait(5000)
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
    base = getattr(sys, "_MEIPASS", None)
    root = Path(base) / "passcheck" if base else Path(__file__).resolve().parent.parent
    return root / "ui" / "assets" / "icon.png"


def run_gui() -> int:
    logging.basicConfig(level=logging.WARNING)
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName(S.APP_NAME)
    app.setWindowIcon(QIcon(str(icon_path())))
    _light_palette(app)
    win = MainWindow()
    win.show()
    return app.exec()
