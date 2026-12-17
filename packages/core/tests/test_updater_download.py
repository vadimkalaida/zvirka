import sys
import tempfile
import threading
from dataclasses import replace

import pytest
from update_fixtures import FakeServer

from zvirka_core import updater
from zvirka_core.update_target import download_dir
from zvirka_core.updater import UpdateError, download, fetch


def noop(done, total):
    return None


@pytest.fixture
def server(monkeypatch):
    s = FakeServer()
    monkeypatch.setattr(updater, "ALLOWED_HOSTS", frozenset({"127.0.0.1"}))
    monkeypatch.setattr(updater, "REQUIRE_HTTPS", False)
    yield s
    s.close()


def test_download_resumes_after_dropped_connections(server, tmp_path):
    server.drop_after(bytes_=300_000, times=3)
    exe = download(server.package(size=1_000_000, parts=2), tmp_path, noop, threading.Event())
    assert exe.read_bytes() == server.payload
    assert any(r.headers.get("Range") for r in server.requests)  # resumed, not restarted


def test_wrong_hash_installs_nothing_and_leaves_no_files(server, tmp_path):
    pkg = replace(server.package(size=50_000), sha256="0" * 64)
    with pytest.raises(UpdateError) as e:
        download(pkg, tmp_path, noop, threading.Event())
    assert e.value.kind == "bad_download" and list(tmp_path.iterdir()) == []


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permissions")
def test_unwritable_folder_is_a_clean_disk_error(server, tmp_path):
    ro = tmp_path / "ro"
    ro.mkdir()
    ro.chmod(0o500)
    try:
        with pytest.raises(UpdateError) as e:
            download(server.package(size=10_000), ro, noop, threading.Event())
        assert e.value.kind == "disk"
    finally:
        ro.chmod(0o700)


def test_cancel_stops_the_download(server, tmp_path):
    ev = threading.Event()
    ev.set()
    with pytest.raises(UpdateError) as e:
        download(server.package(size=10_000), tmp_path, noop, ev)
    assert e.value.kind == "cancelled"


def test_other_version_partial_files_are_never_resumed(server, tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    old = download_dir("zvirka", "0.5.1")
    old.mkdir(parents=True)
    (old / "zvirka-setup-0.5.2.exe").write_bytes(b"GARBAGE")  # wrong version's folder
    new = download_dir("zvirka", "0.5.2")
    exe = download(server.package(size=20_000, name="zvirka-setup-0.5.2.exe"), new, noop,
                   threading.Event())  # fmt: skip
    assert exe.read_bytes() == server.payload


def test_defaults_refuse_plain_http_and_foreign_hosts(no_network):
    for url in ("http://github.com/a", "https://example.com/a"):
        with pytest.raises(UpdateError):
            fetch(url)  # refused before any socket


def test_redirect_to_a_foreign_host_is_refused(server, tmp_path):
    server.redirect_to("http://127.0.0.2/evil")
    with pytest.raises(UpdateError):
        download(server.package(size=1000), tmp_path, noop, threading.Event())
