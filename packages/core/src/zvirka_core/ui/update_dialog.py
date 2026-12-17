"""The update dialog: check → offer → download → install. Network work runs in a QThread."""

from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)

from .. import strings_uk as S
from .. import updater
from ..update_target import UpdateTarget, download_dir

MB = 1024 * 1024


class _Worker(QThread):
    checked = Signal(object)  # Manifest | None
    progress = Signal(int, int)
    downloaded = Signal(object)  # Path
    failed = Signal(str)  # UpdateError.kind

    def __init__(self, target: UpdateTarget, app_dir: Path, parent=None):
        super().__init__(parent)
        self.target, self.app_dir = target, app_dir
        self.cancel = threading.Event()
        self.package = None

    def run(self) -> None:
        try:
            if self.package is None:
                self.checked.emit(updater.check(self.target))
                return
            dest = download_dir(self.target.program, f"{self.version}-{self.package.sha256[:12]}")
            exe = updater.download(
                self.package, dest, lambda d, t: self.progress.emit(d, t), self.cancel
            )
            self.downloaded.emit(exe)
        except updater.UpdateError as e:
            self.failed.emit(e.kind)
        except Exception:  # never let a thread crash the program
            self.failed.emit("offline")


class UpdateDialog(QDialog):
    def __init__(self, target: UpdateTarget, app_dir: Path, parent=None):
        super().__init__(parent)
        self.target, self.app_dir = target, app_dir
        self.setWindowTitle(S.UPDATE_BUTTON)
        self.setMinimumWidth(460)
        self.message = QLabel(S.UPDATE_CHECKING)
        self.message.setWordWrap(True)
        self.bar = QProgressBar()
        self.bar.setVisible(False)
        self.yes_btn = QPushButton(S.UPDATE_YES)
        self.later_btn = QPushButton(S.UPDATE_LATER)
        self.cancel_btn = QPushButton(S.UPDATE_CANCEL)
        for b in (self.yes_btn, self.later_btn, self.cancel_btn):
            b.setVisible(False)
        self.yes_btn.clicked.connect(self._start_download)
        self.later_btn.clicked.connect(self.reject)
        self.cancel_btn.clicked.connect(self.reject)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        for b in (self.yes_btn, self.later_btn, self.cancel_btn):
            buttons.addWidget(b)
        col = QVBoxLayout(self)
        col.addWidget(self.message)
        col.addWidget(self.bar)
        col.addLayout(buttons)

        self.manifest = None
        self.worker = _Worker(target, app_dir, self)
        self.worker.checked.connect(self._checked)
        self.worker.progress.connect(self._progress)
        self.worker.downloaded.connect(self._downloaded)
        self.worker.failed.connect(self._failed)
        self.worker.start()

    def worker_running(self) -> bool:
        return self.worker.isRunning()

    # ------------------------------------------------------------- steps

    def _checked(self, manifest) -> None:
        if manifest is None:
            self.message.setText(S.UPDATE_LATEST.format(version=self.target.version))
            self._only_close()
            return
        self.manifest = manifest
        self.package = updater.choose_package(manifest, self.target, self.app_dir)
        self.message.setText(
            S.UPDATE_OFFER.format(
                new=manifest.version,
                current=self.target.version,
                notes=manifest.notes,
                size_mb=max(1, round(self.package.size / MB)),
            )
        )
        self.yes_btn.setVisible(True)
        self.later_btn.setVisible(True)

    def _start_download(self) -> None:
        self.yes_btn.setVisible(False)
        self.later_btn.setVisible(False)
        self.cancel_btn.setVisible(True)
        self.bar.setVisible(True)
        self.bar.setRange(0, 1000)
        self.message.setText(
            S.UPDATE_DOWNLOADING.format(done_mb=0, total_mb=self.package.size // MB)
        )
        self.worker.wait()
        self.worker.package = self.package
        self.worker.version = self.manifest.version
        self.worker.start()

    def _progress(self, done: int, total: int) -> None:
        self.bar.setValue(int(1000 * done / max(1, total)))
        self.message.setText(S.UPDATE_DOWNLOADING.format(done_mb=done // MB, total_mb=total // MB))

    def _downloaded(self, exe: Path) -> None:
        if self.worker.cancel.is_set():
            return
        self.message.setText(S.UPDATE_INSTALLING)
        self.cancel_btn.setVisible(False)
        try:
            updater.launch_installer(exe)
        except OSError:  # e.g. antivirus blocked the exe: the program stays as it is
            self._failed("launch")
            return
        QApplication.quit()

    def _failed(self, kind: str) -> None:
        self.bar.setVisible(False)
        self.message.setText(getattr(S, f"UPDATE_ERR_{kind.upper()}", S.UPDATE_ERR_OFFLINE))
        self._only_close()

    def _only_close(self) -> None:
        for b in (self.yes_btn, self.later_btn):
            b.setVisible(False)
        self.cancel_btn.setText("OK")
        self.cancel_btn.setVisible(True)

    def reject(self) -> None:
        self.worker.cancel.set()
        self.worker.wait(5000)
        super().reject()

    def closeEvent(self, event) -> None:  # noqa: N802
        self.worker.cancel.set()
        self.worker.wait(5000)
        super().closeEvent(event)
