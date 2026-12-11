"""Verdict banner + results table."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .. import strings_uk as S
from ..models import CheckResult, Status, Verdict

ROW_COLORS = {
    Status.MATCH: QColor("#e7f5ea"),
    Status.MISMATCH: QColor("#fde2e4"),
    Status.CHECK: QColor("#fff3dc"),
}
VERDICT_STYLE = {
    Verdict.ALL_MATCH: ("#1e7b34", "#e7f5ea"),
    Verdict.HAS_MISMATCH: ("#b3261e", "#fde2e4"),
    Verdict.NEEDS_REVIEW: ("#8a5a00", "#fff3dc"),
    Verdict.PASSPORT_UNREADABLE: ("#b3261e", "#fde2e4"),
    Verdict.NO_DS160_FIELDS: ("#b3261e", "#fde2e4"),
}
VERDICT_ICON = {
    Verdict.ALL_MATCH: "✅",
    Verdict.HAS_MISMATCH: "❌",
    Verdict.NEEDS_REVIEW: "⚠️",
    Verdict.PASSPORT_UNREADABLE: "📷",
    Verdict.NO_DS160_FIELDS: "📄",
}
COLUMNS = (S.COL_FIELD, S.COL_DS160, S.COL_PASSPORT, S.COL_STATUS, S.COL_NOTE)


class ResultsView(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.banner = QLabel()
        self.banner.setObjectName("VerdictBanner")
        self.banner.setWordWrap(True)
        self.banner.hide()
        lay.addWidget(self.banner)
        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.setWordWrap(True)
        hdr = self.table.horizontalHeader()
        for i in range(4):
            hdr.setSectionResizeMode(i, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self.table.hide()
        lay.addWidget(self.table, 1)

    def clear(self) -> None:
        self.banner.hide()
        self.table.setRowCount(0)
        self.table.hide()

    def show_result(self, result: CheckResult) -> None:
        fg, bg = VERDICT_STYLE[result.verdict]
        self.banner.setText(f"{VERDICT_ICON[result.verdict]}  {S.VERDICTS[result.verdict]}")
        self.banner.setStyleSheet(
            f"background:{bg}; color:{fg}; border:2px solid {fg}; border-radius:8px;"
            "padding:12px; font-size:18px; font-weight:600;"
        )
        self.banner.show()
        self.table.setRowCount(len(result.rows))
        for r, row in enumerate(result.rows):
            values = (
                S.FIELD_LABELS[row.field],
                row.ds160 or "—",
                row.passport or "—",
                f"{S.STATUS_ICONS[row.status]} {S.STATUS_LABELS[row.status]}",
                S.REASONS[row.reason] if row.reason else "",
            )
            for c, text in enumerate(values):
                item = QTableWidgetItem(text)
                item.setBackground(QBrush(ROW_COLORS[row.status]))
                item.setForeground(QBrush(QColor("#1a1a1a")))
                if c == 3 and row.status is not Status.MATCH:
                    f = item.font()
                    f.setBold(True)
                    item.setFont(f)
                item.setTextAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
                self.table.setItem(r, c, item)
        self.table.resizeRowsToContents()
        self.table.setVisible(bool(result.rows))
