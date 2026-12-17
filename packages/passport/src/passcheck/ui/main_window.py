"""«Звірка» main window: the passport ↔ DS-160 check."""

from __future__ import annotations

from pathlib import Path

from zvirka_core.resources import bundled
from zvirka_core.ui.app import run_app
from zvirka_core.ui.tool_window import ToolWindow
from zvirka_core.update_target import UpdateTarget

from .. import __version__
from .. import strings_uk as S
from .passport_page import PassportPage


class MainWindow(ToolWindow):
    def __init__(self, engine=None):
        target = UpdateTarget("zvirka", "passport", __version__)
        super().__init__(PassportPage(engine), S.APP_TITLE, engine, target)


def icon_path() -> Path:
    return bundled("passcheck", "ui", "assets", "icon.png")


def run_gui() -> int:
    return run_app(S.APP_NAME, icon_path(), MainWindow)
