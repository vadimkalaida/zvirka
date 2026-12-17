"""Bottom line of the window: the version and the «Перевірити оновлення» button.

This module and the window never import the network code; the dialog (and with it
`zvirka_core.updater`) is imported only when the button is clicked in an installed program.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtWidgets import QHBoxLayout, QLabel, QMessageBox, QPushButton, QWidget

from .. import strings_uk as S
from ..update_target import UpdateTarget, install_dir


class UpdateBar(QWidget):
    def __init__(self, target: UpdateTarget, is_busy: Callable[[], bool], parent=None):
        super().__init__(parent)
        self.target = target
        self.is_busy = is_busy
        label = QLabel(S.UPDATE_VERSION.format(version=target.version))
        label.setObjectName("OfflineNote")
        self.button = QPushButton(S.UPDATE_BUTTON)
        self.button.setObjectName("UpdateButton")
        self.button.clicked.connect(self._clicked)
        row = QHBoxLayout(self)
        row.setContentsMargins(6, 0, 6, 0)
        row.addWidget(label)
        row.addWidget(self.button)

    def _clicked(self) -> None:
        title = self.window().windowTitle()
        if self.is_busy():
            QMessageBox.information(self, title, S.UPDATE_BUSY)
            return
        app_dir = install_dir()
        if app_dir is None:
            QMessageBox.information(self, title, S.UPDATE_DEV_ONLY)
            return
        from .update_dialog import UpdateDialog  # the only place that reaches the network code

        UpdateDialog(self.target, app_dir, self.window()).exec()
