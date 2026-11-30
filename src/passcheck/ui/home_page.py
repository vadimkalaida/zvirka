"""Start screen («хаб»): choose a tool."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from .. import strings_uk as S


class HomePage(QWidget):
    open_passport = Signal()
    open_handwriting = Signal()

    def __init__(self, icon_file: str | None = None, parent=None):
        super().__init__(parent)
        title = QLabel(S.APP_NAME)
        title.setObjectName("HubTitle")
        subtitle = QLabel(S.HUB_SUBTITLE)
        subtitle.setObjectName("HubSubtitle")
        logo = QLabel()
        if icon_file:
            logo.setPixmap(QPixmap(icon_file).scaled(
                96, 96, Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation))  # fmt: skip

        self.passport_tile = self._tile(S.HUB_PASSPORT_TITLE, S.HUB_PASSPORT_DESC)
        self.passport_tile.clicked.connect(self.open_passport.emit)
        self.handwriting_tile = self._tile(S.HUB_HW_TITLE, S.HUB_HW_DESC)
        self.handwriting_tile.clicked.connect(self.open_handwriting.emit)

        tiles = QHBoxLayout()
        tiles.addStretch(1)
        tiles.addWidget(self.passport_tile)
        tiles.addSpacing(28)
        tiles.addWidget(self.handwriting_tile)
        tiles.addStretch(1)

        note = QLabel(f"🔒 {S.OFFLINE_NOTE}")
        note.setObjectName("OfflineNote")

        lay = QVBoxLayout(self)
        lay.addStretch(1)
        lay.addWidget(logo, alignment=Qt.AlignmentFlag.AlignHCenter)
        lay.addWidget(title, alignment=Qt.AlignmentFlag.AlignHCenter)
        lay.addWidget(subtitle, alignment=Qt.AlignmentFlag.AlignHCenter)
        lay.addSpacing(36)
        lay.addLayout(tiles)
        lay.addStretch(2)
        lay.addWidget(note, alignment=Qt.AlignmentFlag.AlignHCenter)

    @staticmethod
    def _tile(title: str, desc: str) -> QPushButton:
        b = QPushButton(f"{title}\n\n{desc}")
        b.setObjectName("HubTile")
        b.setMinimumSize(QSize(380, 210))
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        return b
