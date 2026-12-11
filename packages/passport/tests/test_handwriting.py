"""«Рукопис → текст»: layout, Ukrainian spelling fixes, export, end-to-end."""

import cv2
import numpy as np
import pytest
from rapidfuzz.distance import Levenshtein

from passcheck.export import save_docx, save_txt
from passcheck.handwriting import group_rows, layout, recognize
from passcheck.uk_spell import correct_text, correct_word
from zvirka_core.ocr.engine import OcrLine

SAMPLE_TRUTH = "\n".join([
    "Прізвище: Іваненко Олена Петрівна",
    "Дата народження: 05.04.1988, м. Київ",
    "Адреса: м. Львів, вул. Шевченка 12, кв. 7",
    "Місце роботи: ТОВ «Квітка», флорист",
    "Телефон: +380 50 123 45 67",
    "Освіта: КНУ ім. Т. Шевченка, 2010",
])  # fmt: skip


def _l(text, x, y, h=30, conf=0.95):
    return OcrLine(text, (x, y, x + 15 * len(text), y + h), conf)


# ------------------------------------------------------------------ layout


def test_fragments_on_one_line_are_joined_left_to_right():
    rows = group_rows([_l("Олена", 300, 102), _l("Прізвище:", 10, 100), _l("Іваненко", 160, 98)])
    assert [[x.text for x in r] for r in rows] == [["Прізвище:", "Іваненко", "Олена"]]


def test_paragraph_break_on_large_vertical_gap():
    page = layout([_l("перший", 10, 100), _l("другий", 10, 140), _l("третій", 10, 260)])
    assert page.text == "перший\nдругий\n\nтретій"


def test_low_confidence_row_marked_uncertain():
    page = layout([_l("ясно", 10, 100, conf=0.97), _l("каракулі", 10, 140, conf=0.4)])
    assert [r.uncertain for r in page.paragraphs[0]] == [False, True]


def test_empty_page():
    assert layout([]).text == ""


# ------------------------------------------------------------------ spelling


@pytest.mark.parametrize(
    "wrong,right",
    [("Мисце", "Місце"), ("Освита", "Освіта"), ("Львив", "Львів"), ("ПРИЗВИЩЕ", "ПРІЗВИЩЕ"),
     ("призвище", "прізвище"), ("Льbib", "Львів"), ("Ocbita", "Освіта"), ("Петривна", "Петрівна")],
)  # fmt: skip
def test_typical_ocr_swaps_fixed(wrong, right):
    assert correct_word(wrong) == right


@pytest.mark.parametrize(
    "word", ["кит", "кинь", "мила", "сила", "квитка", "Іваненко", "ТОВ", "12", "Street", "email"]
)
def test_real_words_and_names_untouched(word):
    assert correct_word(word) == word


def test_correct_text_counts_changes_and_keeps_punctuation():
    text, n = correct_text("Мисце роботи: ТОВ «Квитка», флорист.")
    assert text == "Місце роботи: ТОВ «Квитка», флорист." and n == 1


# ------------------------------------------------------------------ export


def test_save_txt_utf8_bom_windows_newlines(tmp_path):
    p = save_txt(tmp_path / "a.txt", "Рядок 1\nРядок 2")
    raw = p.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf") and b"\r\n" in raw
    assert p.read_text("utf-8-sig").splitlines() == ["Рядок 1", "Рядок 2"]


def test_save_docx_paragraphs_and_line_breaks(tmp_path):
    from docx import Document

    p = save_docx(tmp_path / "a.docx", "Абзац один\nрядок два\n\nАбзац два")
    assert [x.text for x in Document(p).paragraphs] == ["Абзац один\nрядок два", "Абзац два"]


# ------------------------------------------------------------------ end to end


def test_recognize_handwriting_sample(engine, fixture_image):
    result = recognize(engine, [fixture_image("handwriting_sample.png")])
    cer = Levenshtein.distance(result.text, SAMPLE_TRUTH) / len(SAMPLE_TRUTH)
    assert cer < 0.05, result.text


def test_recognize_rotated_photo(engine, fixture_image):
    img = cv2.rotate(fixture_image("handwriting_sample.png"), cv2.ROTATE_90_CLOCKWISE)
    result = recognize(engine, [img])
    assert "Шевченка" in result.text


def test_recognize_multiple_pages_and_blank(engine, fixture_image):
    blank = np.full((800, 1200, 3), 255, np.uint8)
    result = recognize(engine, [fixture_image("handwriting_sample.png"), blank])
    assert len(result.pages) == 2 and not result.empty
    assert recognize(engine, [blank]).empty


def test_recognize_offline(no_network, fixture_image):
    from zvirka_core.ocr.engine import OcrEngine

    assert not recognize(OcrEngine(), [fixture_image("handwriting_sample.png")]).empty


def test_latin_cursive_only_converted_in_ukrainian_lines():
    assert correct_text("Ocbita: КНУ ім. Т. Шевченка")[0].startswith("Освіта")
    assert correct_text("Street name, email, Lviv")[0] == "Street name, email, Lviv"


@pytest.mark.parametrize(
    ("raw", "fixed"),
    [
        ("Митомирська обл.", "Житомирська обл."),  # cursive Ж read as М
        ("Харківсъка обл", "Харківська обл"),  # Russian ъ for ь
        ("Вінницка обл", "Вінницька обл"),
        ("м. Бар, Вінницкої області", "м. Бар, Вінницької області"),
    ],
)
def test_oblast_name_before_obl_is_snapped_to_the_only_close_oblast(raw, fixed):
    assert correct_text(raw)[0] == fixed


@pytest.mark.parametrize(
    "text",
    [
        "Житомирська обл.",  # already right
        "ЗАПОРІЗЬКА ОБЛ.",
        "Зелена обл.",  # nothing close: not guessed
        "Чернігівська обл.",  # Чернігівська / Чернівецька are close to each other: both kept
        "Чернівецька обл.",
        "Житомирська вулиця",  # no "обл." after it
    ],
)
def test_oblast_fix_leaves_correct_or_unclear_names_alone(text):
    assert correct_text(text)[0] == text
