"""Tool page: DS-160 ↔ passport check (flow F1)."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from zvirka_core.ui.common import page_header
from zvirka_core.ui.input_zone import ImageZone

from .. import strings_uk as S
from .results_view import ResultsView
from .worker import CheckWorker


class PassportPage(QWidget):
    """Tool 1: DS-160 ↔ passport check (flow F1)."""

    back_requested = Signal()

    def __init__(self, engine=None, parent=None):
        super().__init__(parent)
        self.engine = engine
        self._worker: CheckWorker | None = None
        self._running_deep = False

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
        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 4, 8, 8)
        outer.addLayout(page_header(S.TOOL_PASSPORT_TITLE, self.back_requested.emit))
        outer.addWidget(split, 1)

        # --- paste routing: last clicked zone gets Ctrl/Cmd+V
        self._active_zone: ImageZone | None = None
        for zone in (self.ds_zone, self.pp_zone):
            zone.activated.connect(self.set_active_zone)
            zone.changed.connect(self._update_button)
        self.ds_text.textChanged.connect(self._update_button)
        self.set_active_zone(self.ds_zone)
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

    def set_engine(self, engine) -> None:
        self.engine = engine
        self._update_button()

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

    def wait_for_worker(self) -> None:
        if self._worker is not None:
            self._worker.wait(10000)
