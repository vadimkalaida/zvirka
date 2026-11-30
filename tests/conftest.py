from __future__ import annotations

import socket
from pathlib import Path

import cv2
import pytest

FIXTURES = Path(__file__).parent / "fixtures"
PRIVATE = Path(__file__).parent.parent / "samples" / "private"


@pytest.fixture(scope="session")
def engine():
    from passcheck.ocr.engine import OcrEngine

    return OcrEngine()


@pytest.fixture
def fixture_image():
    def load(name: str):
        img = cv2.imread(str(FIXTURES / name))
        assert img is not None, f"missing fixture {name}"
        return img

    return load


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
