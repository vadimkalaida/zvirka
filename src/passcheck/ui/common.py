"""Small shared UI pieces."""

from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton

from .. import strings_uk as S


def page_header(title: str, on_back) -> QHBoxLayout:
    """'← Меню' button + tool title, used at the top of every tool page."""
    row = QHBoxLayout()
    back = QPushButton(S.BACK_TO_MENU)
    back.setObjectName("BackButton")
    back.clicked.connect(on_back)
    label = QLabel(title)
    label.setObjectName("PageTitle")
    row.addWidget(back)
    row.addSpacing(10)
    row.addWidget(label)
    row.addStretch(1)
    return row
