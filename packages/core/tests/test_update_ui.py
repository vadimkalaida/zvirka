import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtWidgets import QLabel, QMessageBox, QPushButton, QWidget  # noqa: E402
from update_fixtures import ZV_050  # noqa: E402

from zvirka_core import strings_uk as S  # noqa: E402
from zvirka_core.ui.tool_window import ToolWindow  # noqa: E402
from zvirka_core.update_target import UpdateTarget  # noqa: E402


class Page(QWidget):
    busy = False

    def set_engine(self, engine):
        pass

    def paste_from_clipboard(self):
        pass

    def wait_for_worker(self):
        pass

    def is_busy(self):
        return self.busy


def make_window(qtbot, target=ZV_050):
    win = ToolWindow(Page(), "T", engine=object(), update_target=target)
    qtbot.addWidget(win)
    win.show()
    return win


def click_update(win):
    win.findChild(QPushButton, "UpdateButton").click()


def capture_boxes(monkeypatch):
    shown = []
    monkeypatch.setattr(
        QMessageBox, "information", lambda parent, title, text, *a: shown.append(text)
    )
    return shown


def frozen(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "App.exe"))


def test_status_bar_shows_version_and_button(qtbot):
    win = make_window(qtbot)
    assert win.findChild(QPushButton, "UpdateButton").text() == S.UPDATE_BUTTON
    texts = [lb.text() for lb in win.findChildren(QLabel)]
    assert S.UPDATE_VERSION.format(version="0.5.0") in texts


def test_running_from_source_never_loads_the_updater(qtbot, monkeypatch):
    for m in ("zvirka_core.updater", "zvirka_core.ui.update_dialog"):
        monkeypatch.delitem(sys.modules, m, raising=False)  # restored after the test
    monkeypatch.delattr(sys, "frozen", raising=False)
    shown = capture_boxes(monkeypatch)
    click_update(make_window(qtbot))
    assert shown == [S.UPDATE_DEV_ONLY]
    assert "zvirka_core.updater" not in sys.modules


def test_busy_page_refuses_to_update(qtbot, monkeypatch, tmp_path):
    frozen(monkeypatch, tmp_path)
    shown = capture_boxes(monkeypatch)
    win = make_window(qtbot)
    win.page.busy = True
    click_update(win)
    assert shown == [S.UPDATE_BUSY]


def _dialog_env(monkeypatch, tmp_path, *, newer=True, slow=False):
    """Frozen app; updater.check/download faked; launch recorded."""
    import threading

    from zvirka_core import updater
    from zvirka_core.updater import Package, Part

    frozen(monkeypatch, tmp_path)
    exe = tmp_path / "zvirka-setup-0.5.1.exe"
    exe.write_bytes(b"x")
    pkg = Package((Part("https://github.com/x", 10 * 1024 * 1024),), "0" * 64, 10 * 1024 * 1024,
                  exe.name)  # fmt: skip
    manifest = updater.Manifest("zvirka", "0.5.1", "Нове", None, pkg, None)
    monkeypatch.setattr(updater, "check", lambda target: manifest if newer else None)
    launched = []
    monkeypatch.setattr(updater, "launch_installer", launched.append)

    def fake_download(package, dest, progress, cancel):
        if slow:
            while not cancel.is_set():
                threading.Event().wait(0.01)
            raise updater.UpdateError("cancelled")
        return exe

    monkeypatch.setattr(updater, "download", fake_download)
    return launched, exe


def test_successful_update_launches_installer_and_quits(qtbot, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QApplication

    from zvirka_core.ui import update_dialog

    launched, exe = _dialog_env(monkeypatch, tmp_path)
    quit_called = []
    monkeypatch.setattr(QApplication, "quit", lambda: quit_called.append(1))
    dlg = update_dialog.UpdateDialog(ZV_050, tmp_path)
    qtbot.addWidget(dlg)
    dlg.show()
    qtbot.waitUntil(lambda: dlg.yes_btn.isVisible(), timeout=5000)
    dlg.yes_btn.click()
    qtbot.waitUntil(lambda: bool(launched), timeout=5000)
    assert launched == [exe] and quit_called


def test_closing_during_download_cancels_and_installs_nothing(qtbot, monkeypatch, tmp_path):
    from zvirka_core.ui import update_dialog

    launched, _ = _dialog_env(monkeypatch, tmp_path, slow=True)
    dlg = update_dialog.UpdateDialog(ZV_050, tmp_path)
    qtbot.addWidget(dlg)
    dlg.show()
    qtbot.waitUntil(lambda: dlg.yes_btn.isVisible(), timeout=5000)
    dlg.yes_btn.click()
    qtbot.wait(100)
    dlg.reject()
    qtbot.waitUntil(lambda: not dlg.worker_running(), timeout=5000)
    assert launched == []


def test_installer_that_cannot_start_shows_an_error_and_keeps_the_program(qtbot, monkeypatch,
                                                                          tmp_path):  # fmt: skip
    from PySide6.QtWidgets import QApplication

    from zvirka_core import updater
    from zvirka_core.ui import update_dialog

    _dialog_env(monkeypatch, tmp_path)

    def blocked(exe):
        raise PermissionError("blocked by antivirus")

    monkeypatch.setattr(updater, "launch_installer", blocked)
    quit_called = []
    monkeypatch.setattr(QApplication, "quit", lambda: quit_called.append(1))
    dlg = update_dialog.UpdateDialog(ZV_050, tmp_path)
    qtbot.addWidget(dlg)
    dlg.show()
    qtbot.waitUntil(lambda: dlg.yes_btn.isVisible(), timeout=5000)
    dlg.yes_btn.click()
    qtbot.waitUntil(lambda: S.UPDATE_ERR_LAUNCH in dlg.message.text(), timeout=5000)
    assert dlg.cancel_btn.isVisible() and not quit_called


def test_latest_version_message(qtbot, monkeypatch, tmp_path):
    from zvirka_core.ui import update_dialog

    _dialog_env(monkeypatch, tmp_path, newer=False)
    dlg = update_dialog.UpdateDialog(ZV_050, tmp_path)
    qtbot.addWidget(dlg)
    dlg.show()
    qtbot.waitUntil(
        lambda: S.UPDATE_LATEST.format(version="0.5.0") in dlg.message.text(), timeout=5000
    )


def test_installer_flags():
    from zvirka_core.updater import INSTALLER_FLAGS

    assert INSTALLER_FLAGS == ("/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/NOCANCEL",
                               "/CLOSEAPPLICATIONS", "/RELAUNCH")  # fmt: skip


def test_all_update_strings_are_ukrainian():
    for name in dir(S):
        if name.startswith("UPDATE_") and name != "UPDATE_VERSION":
            assert any("Ѐ" <= c <= "ӿ" for c in getattr(S, name)), name


_ = (pytest, Path, UpdateTarget)
