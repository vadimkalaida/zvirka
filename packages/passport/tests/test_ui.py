import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtGui import QGuiApplication, QImage  # noqa: E402

from passcheck import strings_uk as S  # noqa: E402
from passcheck.models import Status, Verdict  # noqa: E402
from passcheck.ui.main_window import MainWindow  # noqa: E402
from zvirka_core.ui.input_zone import bgr_to_pixmap, qimage_to_bgr  # noqa: E402


@pytest.fixture
def main(qtbot, engine):
    win = MainWindow(engine=engine)
    qtbot.addWidget(win)
    win.show()
    return win


@pytest.fixture
def window(main):
    """The passport tool page (opened from the start screen)."""
    main.show_passport()
    return main.passport


def _qimage(fixture_image, name):
    from PySide6.QtCore import QSize

    img = fixture_image(name)
    return bgr_to_pixmap(img, QSize(img.shape[1], img.shape[0])).toImage()


def test_paste_goes_to_selected_zone(window, fixture_image):
    window.set_active_zone(window.pp_zone)
    QGuiApplication.clipboard().setImage(_qimage(fixture_image, "ua_passport_specimen.jpg"))
    window.paste_from_clipboard()
    assert len(window.pp_zone.images) == 1
    assert window.ds_zone.images == []


def test_ds160_zone_accepts_multiple_images(window, fixture_image):
    window.ds_zone.add_image(fixture_image("ds160_specimen_personal.png"))
    window.ds_zone.add_image(fixture_image("ds160_specimen_passport.png"))
    assert len(window.ds_zone.images) == 2


def test_passport_zone_replaces_single_image(window, fixture_image):
    window.pp_zone.add_image(fixture_image("ua_passport_specimen.jpg"))
    window.pp_zone.add_image(fixture_image("pol_id_card_synthetic.png"))
    assert len(window.pp_zone.images) == 1


def test_pasted_text_goes_to_text_tab(window):
    window.set_active_zone(window.ds_zone)
    QGuiApplication.clipboard().setText("Name Provided:\tIVANENKO, OLENA")
    window.paste_from_clipboard()
    assert "IVANENKO" in window.ds_text.toPlainText()
    assert window.ds_tabs.currentWidget() is window.ds_text


def test_check_button_requires_both_inputs(window, fixture_image):
    assert not window.check_btn.isEnabled()
    window.pp_zone.add_image(fixture_image("ua_passport_specimen.jpg"))
    assert not window.check_btn.isEnabled()
    window.ds_text.setPlainText("Name Provided:\tTKACHENKO, MARIANA")
    assert window.check_btn.isEnabled()


def test_full_check_renders_table_and_stays_responsive(window, qtbot, fixture_image):
    window.pp_zone.add_image(fixture_image("ua_passport_specimen.jpg"))
    window.ds_zone.add_image(fixture_image("ds160_specimen_personal.png"))
    window.ds_zone.add_image(fixture_image("ds160_specimen_passport.png"))
    window.run_check()
    assert window.check_btn.text() == S.CHECK_BUTTON_RUNNING
    qtbot.waitUntil(lambda: window._worker is None, timeout=60000)
    table = window.results.table
    assert table.rowCount() == 12
    assert S.VERDICTS[Verdict.ALL_MATCH] in window.results.banner.text()
    assert S.STATUS_LABELS[Status.MATCH] in table.item(0, 3).text()


def test_unreadable_passport_shows_message_not_table(window, qtbot, fixture_image):
    import numpy as np

    window.pp_zone.add_image(np.full((600, 900, 3), 255, np.uint8))
    window.ds_zone.add_image(fixture_image("ds160_specimen_personal.png"))
    window.run_check()
    qtbot.waitUntil(lambda: window._worker is None, timeout=60000)
    assert S.VERDICTS[Verdict.PASSPORT_UNREADABLE] in window.results.banner.text()
    assert not window.results.table.isVisible()


def test_new_client_clears_everything(window, fixture_image):
    window.pp_zone.add_image(fixture_image("ua_passport_specimen.jpg"))
    window.ds_zone.add_image(fixture_image("ds160_specimen_personal.png"))
    window.ds_text.setPlainText("x")
    window.new_client()
    assert window.pp_zone.images == [] and window.ds_zone.images == []
    assert window.ds_text.toPlainText() == ""
    assert not window.results.banner.isVisible()


def test_qimage_roundtrip_preserves_pixels(fixture_image):
    img = fixture_image("pol_id_card_synthetic.png")
    h, w = img.shape[:2]
    from PySide6.QtCore import QSize

    back = qimage_to_bgr(bgr_to_pixmap(img, QSize(w, h)).toImage())
    assert back.shape == img.shape
    assert abs(int(back.mean()) - int(img.mean())) <= 1


def test_all_visible_strings_are_ukrainian():
    # Sanity: UI string constants contain Cyrillic (no English UI text slipped in).
    import re

    ui_names = [n for n in dir(S) if n.isupper() and isinstance(getattr(S, n), str)]
    allowed_latin = {"APP_TITLE", "DS160_ZONE_TITLE", "COL_DS160", "IMAGE_FILTER"}
    for name in ui_names:
        if name in allowed_latin:
            continue
        assert re.search(r"[А-Яа-яІіЇїЄєҐґ]", getattr(S, name)), name


def test_qimage_null_paste_is_ignored(window):
    window.pp_zone.paste_qimage(QImage())
    assert window.pp_zone.images == []


def test_app_icon_is_bundled_and_loads():
    from PySide6.QtGui import QIcon

    from passcheck.ui.main_window import icon_path

    assert icon_path().is_file()
    assert not QIcon(str(icon_path())).isNull()


def test_deep_scan_button_runs_deep_check(window, qtbot, fixture_image):
    assert not window.deep_btn.isEnabled()
    window.pp_zone.add_image(fixture_image("ua_passport_specimen_web.png"))
    window.ds_zone.add_image(fixture_image("ds160_specimen_personal.png"))
    window.ds_zone.add_image(fixture_image("ds160_specimen_passport.png"))
    assert window.deep_btn.isEnabled()
    window.deep_btn.click()
    assert window.deep_btn.text() == S.DEEP_SCAN_RUNNING
    assert not window.check_btn.isEnabled()
    qtbot.waitUntil(lambda: window._worker is None, timeout=120000)
    assert window.results.table.rowCount() == 12
    assert window.deep_btn.text() == S.DEEP_SCAN_BUTTON


# ------------------------------------------------------------------ hub


def test_app_opens_on_start_screen_and_navigates(main):
    assert main.stack.currentWidget() is main.home
    main.home.handwriting_tile.click()
    assert main.stack.currentWidget() is main.handwriting
    main.handwriting.back_requested.emit()
    assert main.stack.currentWidget() is main.home
    main.home.passport_tile.click()
    assert main.stack.currentWidget() is main.passport


def test_paste_goes_to_current_tool(main, fixture_image):
    main.show_handwriting()
    QGuiApplication.clipboard().setImage(_qimage(fixture_image, "pol_id_card_synthetic.png"))
    main._paste()
    assert len(main.handwriting.zone.images) == 1
    assert main.passport.pp_zone.images == [] and main.passport.ds_zone.images == []


# ------------------------------------------------------------------ handwriting tool


@pytest.fixture
def hw(main):
    main.show_handwriting()
    return main.handwriting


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
