"""Tool page: «Рукопис → текст» — photos of handwritten pages -> editable text -> .docx / .txt."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QTextCursor, QTextFormat
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from .. import strings_uk as S
from ..export import save_docx, save_txt
from .common import page_header
from .input_zone import ImageZone
from .worker import HandwritingWorker

UNCERTAIN_BG = QColor("#fff1a8")


class HandwritingPage(QWidget):
    back_requested = Signal()

    def __init__(self, engine=None, parent=None):
        super().__init__(parent)
        self.engine = engine
        self._worker: HandwritingWorker | None = None

        # --- left: page photos
        self.zone = ImageZone(S.HW_ZONE_HINT, multi=True, thumb_size=QSize(240, 300))
        self.zone.changed.connect(self._update_buttons)
        self.spellfix = QCheckBox(S.HW_SPELLFIX)
        self.spellfix.setChecked(True)
        self.spellfix.setToolTip(S.HW_SPELLFIX_TOOLTIP)
        self.run_btn = QPushButton(S.HW_RUN)
        self.run_btn.setObjectName("CheckButton")
        self.run_btn.clicked.connect(self.run)
        left_box = QGroupBox(S.HW_PHOTOS_TITLE)
        ll = QVBoxLayout(left_box)
        ll.addWidget(self.zone, 1)
        ll.addWidget(self.spellfix)
        ll.addWidget(self.run_btn)

        # --- right: editable result
        self.editor = QPlainTextEdit()
        self.editor.setPlaceholderText(S.HW_EDITOR_PLACEHOLDER)
        self.editor.textChanged.connect(self._update_buttons)
        self.info = QLabel(S.HW_INFO_IDLE)
        self.info.setObjectName("OfflineNote")
        self.info.setWordWrap(True)
        self.save_docx_btn = QPushButton(S.HW_SAVE_DOCX)
        self.save_docx_btn.clicked.connect(lambda: self.save("docx"))
        self.save_txt_btn = QPushButton(S.HW_SAVE_TXT)
        self.save_txt_btn.clicked.connect(lambda: self.save("txt"))
        self.copy_btn = QPushButton(S.HW_COPY)
        self.copy_btn.clicked.connect(self.copy)
        self.clear_btn = QPushButton(S.HW_CLEAR)
        self.clear_btn.clicked.connect(self.clear)
        actions = QHBoxLayout()
        for b in (self.save_docx_btn, self.save_txt_btn, self.copy_btn):
            actions.addWidget(b)
        actions.addStretch(1)
        actions.addWidget(self.clear_btn)
        right_box = QGroupBox(S.HW_TEXT_TITLE)
        rl = QVBoxLayout(right_box)
        rl.addWidget(self.info)
        rl.addWidget(self.editor, 1)
        rl.addLayout(actions)

        split = QSplitter(Qt.Orientation.Horizontal)
        split.addWidget(left_box)
        split.addWidget(right_box)
        split.setSizes([480, 780])

        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 4, 8, 8)
        outer.addLayout(page_header(S.TOOL_HANDWRITING_TITLE, self.back_requested.emit))
        outer.addWidget(split, 1)
        self.zone.set_active(True)
        self._update_buttons()

    # ---------------------------------------------------------------- state

    def set_engine(self, engine) -> None:
        self.engine = engine
        self._update_buttons()

    def _update_buttons(self) -> None:
        running = self._worker is not None
        if self.engine is None:
            self.run_btn.setText(S.CHECK_BUTTON_LOADING)
        elif running:
            self.run_btn.setText(S.HW_RUNNING)
        else:
            self.run_btn.setText(S.HW_RUN)
        self.run_btn.setEnabled(self.engine is not None and not running and bool(self.zone.images))
        has_text = bool(self.editor.toPlainText().strip())
        for b in (self.save_docx_btn, self.save_txt_btn, self.copy_btn):
            b.setEnabled(has_text and not running)

    def paste_from_clipboard(self) -> None:
        cb = QGuiApplication.clipboard()
        md = cb.mimeData()
        if md.hasImage():
            self.zone.paste_qimage(cb.image())
        elif md.hasUrls():
            self.zone.add_paths([u.toLocalFile() for u in md.urls() if u.isLocalFile()])

    # ---------------------------------------------------------------- recognition

    def run(self) -> None:
        if not self.run_btn.isEnabled():
            return
        self.info.setText(S.HW_INFO_RUNNING)
        self._worker = HandwritingWorker(self.engine, self.zone.images, self.spellfix.isChecked())
        self._worker.finished_ok.connect(self._show)
        self._worker.failed.connect(self._failed)
        self._worker.finished.connect(self._done)
        self._update_buttons()
        self._worker.start()

    def _show(self, result) -> None:
        if result.empty:
            self.editor.clear()
            self.info.setText(S.HW_INFO_EMPTY)
            return
        self.editor.setPlainText(result.text)
        self._highlight_uncertain(result)
        n_unc = sum(r.uncertain for r in result.rows)
        self.info.setText(
            S.HW_INFO_DONE.format(
                rows=len(result.rows), uncertain=n_unc, fixed=result.corrected_words
            )  # fmt: skip
        )

    def _highlight_uncertain(self, result) -> None:
        """Yellow background on rows the recognizer wasn't sure about (not saved to files)."""
        doc = self.editor.document()
        selections = []
        block = doc.begin()
        rows = iter(result.rows)
        current = next(rows, None)
        while block.isValid() and current is not None:
            if block.text() == current.text:
                if current.uncertain:
                    sel = QTextEdit.ExtraSelection()
                    sel.format.setBackground(UNCERTAIN_BG)
                    sel.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
                    sel.cursor = QTextCursor(block)
                    selections.append(sel)
                current = next(rows, None)
            block = block.next()
        self.editor.setExtraSelections(selections)

    def _failed(self, error_type: str) -> None:
        self.info.setText(S.HW_INFO_IDLE)
        QMessageBox.warning(self, S.APP_NAME, f"{S.ERROR_UNEXPECTED} ({error_type})")

    def _done(self) -> None:
        if self._worker is not None:
            self._worker.deleteLater()
        self._worker = None
        self._update_buttons()

    def wait_for_worker(self) -> None:
        if self._worker is not None:
            self._worker.wait(30000)

    # ---------------------------------------------------------------- output

    def save(self, kind: str) -> str | None:
        text = self.editor.toPlainText()
        if not text.strip():
            return None
        name = S.HW_DEFAULT_NAME + (".docx" if kind == "docx" else ".txt")
        filt = S.HW_FILTER_DOCX if kind == "docx" else S.HW_FILTER_TXT
        path, _ = QFileDialog.getSaveFileName(self, S.HW_SAVE_DIALOG, name, filt)
        if not path:
            return None
        try:
            (save_docx if kind == "docx" else save_txt)(path, text)
        except OSError as exc:
            QMessageBox.warning(self, S.APP_NAME, f"{S.HW_SAVE_ERROR}\n{exc}")
            return None
        self.info.setText(S.HW_INFO_SAVED.format(path=path))
        return path

    def copy(self) -> None:
        QGuiApplication.clipboard().setText(self.editor.toPlainText())
        self.info.setText(S.HW_INFO_COPIED)

    def clear(self) -> None:
        self.zone.clear()
        self.editor.clear()
        self.editor.setExtraSelections([])
        self.info.setText(S.HW_INFO_IDLE)
        self._update_buttons()
