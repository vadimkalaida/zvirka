"""«Рукопис» main window: handwriting → text."""

from __future__ import annotations

from pathlib import Path

from zvirka_core.resources import bundled
from zvirka_core.ui.app import run_app
from zvirka_core.ui.tool_window import ToolWindow
from zvirka_core.update_target import UpdateTarget

from .. import __version__, vlm
from .. import strings_uk as S
from .handwriting_page import HandwritingPage


class MainWindow(ToolWindow):
    def __init__(self, engine=None):
        target = UpdateTarget(
            "rukopys", "handwriting", __version__, (vlm.MODEL_FILE, vlm.MMPROJ_FILE)
        )
        super().__init__(HandwritingPage(engine), S.APP_TITLE, engine, target)


def icon_path() -> Path:
    return bundled("rukopys", "ui", "assets", "icon.png")


def run_gui() -> int:
    return run_app(S.APP_NAME, icon_path(), MainWindow)
