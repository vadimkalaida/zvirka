from __future__ import annotations

import socket
from pathlib import Path

import cv2
import pytest

ROOT = Path(__file__).resolve().parent
FIXTURE_DIRS = [
    *(ROOT / "packages" / p / "tests" / "fixtures" for p in ("core", "passport", "handwriting")),
    # Specimens the built programs carry for --self-test: one copy serves the tests too.
    ROOT / "packages" / "passport" / "src" / "passcheck" / "selftest",
    ROOT / "packages" / "handwriting" / "src" / "rukopys" / "selftest",
]
PRIVATE = ROOT / "samples" / "private"


def _fixture_path(name: str) -> Path:
    for d in FIXTURE_DIRS:
        if (d / name).is_file():
            return d / name
    raise AssertionError(f"missing fixture {name}")


@pytest.fixture(scope="session")
def engine():
    from zvirka_core.ocr.engine import OcrEngine

    return OcrEngine()


@pytest.fixture
def fixture_image():
    def load(name: str):
        img = cv2.imread(str(_fixture_path(name)))
        assert img is not None, f"unreadable fixture {name}"
        return img

    return load


@pytest.fixture
def fixture_image_path():
    """Path of a fixture file, wherever it lives (core, passport or handwriting tests)."""
    return _fixture_path


class NetworkBlocked(AssertionError):
    pass


@pytest.fixture
def no_network(monkeypatch):
    """Fail loudly if anything tries to open a network connection (R16)."""

    def guard(*args, **kwargs):
        raise NetworkBlocked("network access attempted during an offline-only operation")

    monkeypatch.setattr(socket, "socket", guard)
    monkeypatch.setattr(socket, "create_connection", guard)
    monkeypatch.setattr(socket, "getaddrinfo", guard)
    yield
