"""Tool page: «Рукопис → текст» — photos of handwritten pages -> editable text -> .docx / .txt."""

from __future__ import annotations

from PySide6.QtCore import QElapsedTimer, QSize, Qt, QTimer, Signal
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

from zvirka_core.ui.common import page_header
from zvirka_core.ui.input_zone import ImageZone

from .. import strings_uk as S
from ..export import save_docx, save_txt
from .worker import HandwritingWorker

UNCERTAIN_BG = QColor("#fff1a8")


class HandwritingPage(QWidget):
    back_requested = Signal()

    def __init__(self, engine=None, parent=None):
        super().__init__(parent)
        self.engine = engine
        self._worker: HandwritingWorker | None = None
        self._running_ai = False

        # --- left: page photos
        self.zone = ImageZone(S.HW_ZONE_HINT, multi=True, thumb_size=QSize(240, 300))
        self.zone.changed.connect(self._update_buttons)
        self.spellfix = QCheckBox(S.HW_SPELLFIX)
        self.spellfix.setChecked(True)
        self.spellfix.setToolTip(S.HW_SPELLFIX_TOOLTIP)
        self.run_btn = QPushButton(S.HW_RUN)
        self.run_btn.setObjectName("CheckButton")
        self.run_btn.clicked.connect(self.run)
        from ..vlm import locate

        self.ai_runtime = locate()
        self.ai_btn = QPushButton(S.HW_RUN_AI)
        self.ai_btn.setObjectName("DeepScanButton")
        self.ai_btn.setToolTip(S.HW_RUN_AI_TOOLTIP)
        self.ai_btn.clicked.connect(lambda: self.run(ai=True))
        self.ai_btn.setVisible(self.ai_runtime is not None)
        self.cancel_btn = QPushButton(S.HW_CANCEL)
        self.cancel_btn.clicked.connect(self.cancel)
        self.cancel_btn.setVisible(False)
        self._elapsed = QElapsedTimer()
        self._ticker = QTimer(self)
        self._ticker.setInterval(1000)
        self._ticker.timeout.connect(self._tick)
        self._ai_status = ""
        left_box = QGroupBox(S.HW_PHOTOS_TITLE)
        ll = QVBoxLayout(left_box)
        ll.addWidget(self.zone, 1)
        ll.addWidget(self.spellfix)
        ll.addWidget(self.run_btn)
        ll.addWidget(self.ai_btn)
        ll.addWidget(self.cancel_btn)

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
            self.run_btn.setText(S.HW_LOADING)
        elif running:
            self.run_btn.setText(S.HW_RUNNING)
        else:
            self.run_btn.setText(S.HW_RUN)
        ready = self.engine is not None and not running and bool(self.zone.images)
        self.run_btn.setEnabled(ready)
        self.ai_btn.setEnabled(ready)
        self.cancel_btn.setVisible(running and self._running_ai)
        self.editor.setReadOnly(running)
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

    def run(self, ai: bool = False) -> None:
        if not self.run_btn.isEnabled() or (ai and self.ai_runtime is None):
            return
        self._running_ai = ai
        self.info.setText(S.HW_INFO_RUNNING_AI_START if ai else S.HW_INFO_RUNNING)
        self._worker = HandwritingWorker(
            self.engine, self.zone.images, self.spellfix.isChecked(),
            ai_runtime=self.ai_runtime if ai else None,
        )  # fmt: skip
        self._worker.finished_ok.connect(self._show)
        self._worker.failed.connect(self._failed)
        self._worker.cancelled.connect(self._cancelled)
        self._worker.progress.connect(self._progress)
        self._worker.finished.connect(self._done)
        if ai:
            self.editor.clear()
            self.editor.setExtraSelections([])
            self._elapsed.start()
            self._ai_status = S.HW_INFO_RUNNING_AI.format(page=1, pages=len(self.zone.images))
            self._ticker.start()
        self._update_buttons()
        self._worker.start()

    def _progress(self, page: int, pages: int, text: str) -> None:
        self._ai_status = S.HW_INFO_RUNNING_AI.format(page=page + 1, pages=pages)
        self.editor.setPlainText(text)
        self.editor.moveCursor(QTextCursor.MoveOperation.End)

    def _tick(self) -> None:
        secs = self._elapsed.elapsed() // 1000
        self.info.setText(f"{self._ai_status}  ⏱ {secs // 60}:{secs % 60:02d}")

    def cancel(self) -> None:
        if self._worker is not None:
            self._worker.cancel_event.set()
            self.info.setText(S.HW_INFO_CANCELLING)

    def _cancelled(self) -> None:
        self.editor.clear()
        self.info.setText(S.HW_INFO_CANCELLED)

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
        self._ticker.stop()
        if self._worker is not None:
            self._worker.deleteLater()
        self._worker = None
        self._running_ai = False
        self._update_buttons()

    def wait_for_worker(self) -> None:
        if self._worker is not None:
            self._worker.cancel_event.set()  # closing the window stops a long AI run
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
