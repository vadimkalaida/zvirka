import numpy as np
import pytest

from passcheck.ocr.engine import ModelMissingError, OcrEngine, OcrLine, sort_lines


def test_reads_specimen_mrz_and_bilingual_labels(engine, fixture_image):
    lines = engine.read(fixture_image("ua_passport_specimen.jpg"))
    texts = [ln.text for ln in lines]
    assert "XX000000<0UKR9108242F23092571234567890<<<<70" in texts
    # Exact characters differ slightly across CPUs (Windows vs macOS float kernels can turn a
    # borderline "e" into Cyrillic "е"), so check the label the way the app finds it.
    from passcheck.passport_ua import find_anchor

    assert find_anchor(lines, "issue") is not None
    assert all(0.0 <= ln.confidence <= 1.0 for ln in lines)


def test_blank_image_returns_no_lines(engine):
    assert engine.read(np.full((400, 600, 3), 255, np.uint8)) == []


def test_tiny_image_returns_no_lines(engine):
    assert engine.read(np.full((4, 4, 3), 255, np.uint8)) == []


def test_missing_model_raises_clear_error(tmp_path):
    with pytest.raises(ModelMissingError, match="inference.onnx"):
        OcrEngine(models_dir=tmp_path)


def test_unknown_recognizer_rejected(engine):
    with pytest.raises(ValueError):
        engine.recognize([np.zeros((48, 100, 3), np.uint8)], "klingon")


def test_engine_runs_with_network_blocked(no_network, fixture_image):
    # Fresh engine inside the guard: model loading must not touch the network either.
    lines = OcrEngine().read(fixture_image("ua_passport_specimen.jpg"))
    assert lines


def test_sort_lines_groups_rows_left_to_right():
    a = OcrLine("right", (500, 100, 600, 120), 1.0)
    b = OcrLine("left", (10, 102, 100, 122), 1.0)
    c = OcrLine("below", (10, 200, 100, 220), 1.0)
    assert [ln.text for ln in sort_lines([c, a, b])] == ["left", "right", "below"]
