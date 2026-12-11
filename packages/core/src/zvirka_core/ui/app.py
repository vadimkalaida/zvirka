"""Start-up shared by both programs: light palette, style sheet, application icon and name."""

from __future__ import annotations

import logging
import sys
from collections.abc import Callable
from pathlib import Path

from PySide6.QtGui import QColor, QIcon, QPalette
from PySide6.QtWidgets import QApplication, QMainWindow

BASE_STYLE = """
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


def apply_light_style(app: QApplication, extra_style: str = "") -> None:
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
    app.setStyleSheet(BASE_STYLE + extra_style)


def run_app(app_name: str, icon: Path, make_window: Callable[[], QMainWindow]) -> int:
    """Create the application, show the program's window and run until it closes."""
    logging.basicConfig(level=logging.WARNING)
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName(app_name)
    app.setWindowIcon(QIcon(str(icon)))
    apply_light_style(app)
    win = make_window()
    win.show()
    return app.exec()
