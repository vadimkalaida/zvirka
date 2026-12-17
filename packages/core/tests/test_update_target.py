import sys
import tempfile

import pytest

from zvirka_core.update_target import (
    cleanup_downloads,
    download_dir,
    install_dir,
    installed_model_id,
    manifest_urls,
    parse_version,
)


def test_manifest_urls_point_at_the_channel_release():
    base = "https://github.com/vadimkalaida/zvirka/releases/download/handwriting-channel"
    assert manifest_urls("handwriting") == (f"{base}/latest.json", f"{base}/latest.json.sig")


@pytest.mark.parametrize("a,b", [("0.5.0", "0.4.0"), ("0.10.0", "0.9.9"), ("1.0", "0.99.99")])
def test_versions_compare_numerically(a, b):
    assert parse_version(a) > parse_version(b)


@pytest.mark.parametrize("bad", ["", "v0.5", "0.5.0-beta", "0..1"])
def test_bad_version_is_rejected(bad):
    with pytest.raises(ValueError):
        parse_version(bad)


def test_installed_model_id_needs_the_id_file_and_every_model_file(tmp_path):
    files = ("a.gguf", "b.gguf")
    m = tmp_path / "models"
    m.mkdir()
    (m / "model_id.txt").write_text("66358cb18bb6\n")
    (m / "a.gguf").write_bytes(b"x")
    assert installed_model_id(tmp_path, files) is None  # b.gguf missing
    (m / "b.gguf").write_bytes(b"x")
    assert installed_model_id(tmp_path, files) == "66358cb18bb6"


def test_download_dir_is_per_program_and_version(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    assert download_dir("rukopys", "0.5.1") == tmp_path / "zvirka-update" / "rukopys" / "0.5.1"


def test_cleanup_removes_old_downloads_and_tolerates_none(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    cleanup_downloads("zvirka")  # nothing there: no error
    d = download_dir("zvirka", "0.5.0")
    d.mkdir(parents=True)
    (d / "x.exe").write_bytes(b"1")
    cleanup_downloads("zvirka")
    assert not download_dir("zvirka").exists()


def test_install_dir_only_when_frozen(monkeypatch):
    monkeypatch.delattr(sys, "frozen", raising=False)
    assert install_dir() is None
