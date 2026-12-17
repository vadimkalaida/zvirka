import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QSize  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402

from rukopys import strings_uk as S  # noqa: E402
from rukopys.ui.handwriting_page import HandwritingPage  # noqa: E402
from rukopys.ui.main_window import MainWindow  # noqa: E402
from zvirka_core import strings_uk as CORE_S  # noqa: E402
from zvirka_core.ui.input_zone import bgr_to_pixmap  # noqa: E402


@pytest.fixture
def main(qtbot, engine):
    win = MainWindow(engine=engine)
    qtbot.addWidget(win)
    win.show()
    return win


@pytest.fixture
def hw(main):
    """The handwriting tool page: the whole window of «Рукопис»."""
    return main.page


def test_app_opens_on_handwriting_tool(main):
    assert isinstance(main.page, HandwritingPage)
    assert main.windowTitle().startswith("Рукопис")


def test_paste_goes_to_the_tool(main, fixture_image):
    img = fixture_image("handwriting_sample.png")
    QGuiApplication.clipboard().setImage(
        bgr_to_pixmap(img, QSize(img.shape[1], img.shape[0])).toImage()
    )
    main._paste()  # the window's Ctrl+V
    assert len(main.page.zone.images) == 1


def test_all_visible_strings_are_ukrainian():
    import re

    for module in (S, CORE_S):
        names = [n for n in dir(module) if n.isupper() and isinstance(getattr(module, n), str)]
        for name in names:
            if name == "IMAGE_FILTER":
                continue
            assert re.search(r"[А-Яа-яІіЇїЄєҐґ]", getattr(module, name)), name


def test_app_icon_is_bundled_and_loads():
    from PySide6.QtGui import QIcon

    from rukopys.ui.main_window import icon_path

    assert icon_path().is_file()
    assert not QIcon(str(icon_path())).isNull()


# ------------------------------------------------------------------ handwriting tool


def test_handwriting_run_fills_editor(hw, qtbot, fixture_image):
    assert not hw.run_btn.isEnabled()
    hw.zone.add_image(fixture_image("handwriting_sample.png"))
    assert hw.run_btn.isEnabled()
    hw.run()
    qtbot.waitUntil(lambda: hw._worker is None, timeout=60000)
    text = hw.editor.toPlainText()
    assert "Прізвище" in text and "Шевченка" in text
    assert hw.save_docx_btn.isEnabled()


def test_handwriting_save_docx_and_txt(hw, qtbot, tmp_path, monkeypatch):
    from docx import Document

    hw.editor.setPlainText("Прізвище: Іваненко\nМісто: Львів\n\nДругий абзац")
    target = tmp_path / "out"
    monkeypatch.setattr(
        "rukopys.ui.handwriting_page.QFileDialog.getSaveFileName",
        lambda *a, **k: (str(target) + (".docx" if "docx" in a[2] else ".txt"), ""),
    )
    docx_path = hw.save("docx")
    txt_path = hw.save("txt")
    paras = [p.text for p in Document(docx_path).paragraphs]
    assert paras == ["Прізвище: Іваненко\nМісто: Львів", "Другий абзац"]
    assert open(txt_path, encoding="utf-8-sig").read().splitlines()[:2] == [
        "Прізвище: Іваненко", "Місто: Львів"]  # fmt: skip


def test_handwriting_clear(hw, fixture_image):
    hw.zone.add_image(fixture_image("handwriting_sample.png"))
    hw.editor.setPlainText("щось")
    hw.clear()
    assert hw.zone.images == [] and hw.editor.toPlainText() == ""
    assert not hw.copy_btn.isEnabled()


def test_main_window_has_an_update_button_for_this_program(main):
    from PySide6.QtWidgets import QPushButton

    from rukopys import __version__, vlm
    from zvirka_core.ui.update_bar import UpdateBar

    assert main.findChild(QPushButton, "UpdateButton") is not None
    t = main.findChild(UpdateBar).target
    assert (t.program, t.channel, t.version) == ("rukopys", "handwriting", __version__)
    assert t.model_files == (vlm.MODEL_FILE, vlm.MMPROJ_FILE)
