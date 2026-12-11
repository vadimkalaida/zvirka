import sys

from zvirka_core.resources import bundled


def test_bundled_resolves_dev_layout():
    assert bundled("zvirka_core", "ocr", "models", "det", "inference.onnx").is_file()
    assert bundled("zvirka_core", "data", "places_ua.tsv.gz").is_file()


def test_bundled_resolves_frozen_layout(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    expected = tmp_path / "rukopys" / "data" / "uk_words.tsv.gz"
    assert bundled("rukopys", "data", "uk_words.tsv.gz") == expected
