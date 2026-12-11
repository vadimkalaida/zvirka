"""Drop / click / paste zones holding in-memory images (never written to disk, R17)."""

from __future__ import annotations

import cv2
import numpy as np
from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .. import strings_uk as S
from ..imaging import ImageLoadError, limit_size, load_image


def qimage_to_bgr(qimg: QImage) -> np.ndarray:
    qimg = qimg.convertToFormat(QImage.Format.Format_RGB888)
    w, h, bpl = qimg.width(), qimg.height(), qimg.bytesPerLine()
    arr = np.frombuffer(qimg.constBits(), np.uint8, count=bpl * h).reshape(h, bpl)
    rgb = arr[:, : w * 3].reshape(h, w, 3)
    return limit_size(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR).copy())


def bgr_to_pixmap(img: np.ndarray, max_size: QSize) -> QPixmap:
    rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    h, w = rgb.shape[:2]
    qimg = QImage(rgb.data, w, h, 3 * w, QImage.Format.Format_RGB888).copy()
    return QPixmap.fromImage(qimg).scaled(
        max_size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
    )


class _Thumb(QFrame):
    removed = Signal(object)

    def __init__(self, image: np.ndarray, size: QSize, parent=None):
        super().__init__(parent)
        self.image = image
        lay = QVBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        pic = QLabel()
        pic.setPixmap(bgr_to_pixmap(image, size))
        pic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(pic)
        rm = QToolButton()
        rm.setText(f"✕ {S.REMOVE_IMAGE}")
        rm.clicked.connect(lambda: self.removed.emit(self))
        lay.addWidget(rm, alignment=Qt.AlignmentFlag.AlignCenter)


class ImageZone(QFrame):
    """Accepts images by drag-and-drop, click (file picker) or paste (when active)."""

    changed = Signal()
    activated = Signal(object)

    def __init__(self, hint: str, multi: bool, thumb_size: QSize, parent=None):
        super().__init__(parent)
        self.multi = multi
        self.thumb_size = thumb_size
        self.setAcceptDrops(True)
        self.setObjectName("ImageZone")
        self.setProperty("active", False)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._thumbs: list[_Thumb] = []

        outer = QVBoxLayout(self)
        self._hint = QLabel(hint)
        self._hint.setWordWrap(True)
        self._hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._hint.setObjectName("ZoneHint")
        outer.addWidget(self._hint)
        self._paste_badge = QLabel(S.PASTE_TARGET_HINT)
        self._paste_badge.setObjectName("PasteBadge")
        self._paste_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._paste_badge.hide()
        outer.addWidget(self._paste_badge)
        self.browse_btn = QPushButton(S.BROWSE_BUTTON)
        self.browse_btn.clicked.connect(self._browse_clicked)
        outer.addWidget(self.browse_btn, alignment=Qt.AlignmentFlag.AlignCenter)

        self._strip = QWidget()
        self._strip_layout = QHBoxLayout(self._strip)
        self._strip_layout.setAlignment(Qt.AlignmentFlag.AlignLeft)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self._strip)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(scroll, 1)

    # ---------------------------------------------------------------- state

    @property
    def images(self) -> list[np.ndarray]:
        return [t.image for t in self._thumbs]

    def set_active(self, active: bool) -> None:
        self.setProperty("active", active)
        self._paste_badge.setVisible(active)
        self.style().unpolish(self)
        self.style().polish(self)

    def add_image(self, image: np.ndarray) -> None:
        if not self.multi:
            self.clear()
        thumb = _Thumb(image, self.thumb_size)
        thumb.removed.connect(self._remove)
        self._thumbs.append(thumb)
        self._strip_layout.addWidget(thumb)
        self._hint.setVisible(False)
        self.changed.emit()

    def clear(self) -> None:
        for t in self._thumbs:
            t.setParent(None)
            t.deleteLater()
        self._thumbs.clear()
        self._hint.setVisible(True)
        self.changed.emit()

    def _remove(self, thumb: _Thumb) -> None:
        self._thumbs.remove(thumb)
        thumb.setParent(None)
        thumb.deleteLater()
        self._hint.setVisible(not self._thumbs)
        self.changed.emit()

    # ---------------------------------------------------------------- input

    def mousePressEvent(self, event):  # noqa: N802 (Qt API)
        # A click only selects this zone as the paste target; files come via the button.
        self.activated.emit(self)
        super().mousePressEvent(event)

    def _browse_clicked(self) -> None:
        self.activated.emit(self)
        self.open_files()

    def open_files(self) -> None:
        mode = QFileDialog.getOpenFileNames if self.multi else QFileDialog.getOpenFileName
        result = mode(self, S.OPEN_IMAGES_DIALOG, "", S.IMAGE_FILTER)
        paths = result[0] if isinstance(result[0], list) else [result[0]]
        self.add_paths([p for p in paths if p])

    def add_paths(self, paths: list[str]) -> None:
        for path in paths if self.multi else paths[:1]:
            try:
                self.add_image(load_image(path))
            except ImageLoadError:
                QMessageBox.warning(
                    self, QApplication.applicationName(), f"{S.ERROR_IMAGE_LOAD}:\n{path}"
                )

    def paste_qimage(self, qimg: QImage) -> None:
        if not qimg.isNull():
            self.add_image(qimage_to_bgr(qimg))

    def dragEnterEvent(self, event):  # noqa: N802
        md = event.mimeData()
        if md.hasUrls() or md.hasImage():
            event.acceptProposedAction()

    def dropEvent(self, event):  # noqa: N802
        self.activated.emit(self)
        md = event.mimeData()
        if md.hasUrls():
            self.add_paths([u.toLocalFile() for u in md.urls() if u.isLocalFile()])
        elif md.hasImage():
            self.paste_qimage(QImage(md.imageData()))
        event.acceptProposedAction()
