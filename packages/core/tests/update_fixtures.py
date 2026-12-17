"""Shared helpers for the updater tests: a throwaway signing key and manifest builders."""

from __future__ import annotations

import hashlib
import json

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from zvirka_core.update_target import UpdateTarget

_KEY = Ed25519PrivateKey.generate()
PUB = (
    _KEY.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()
)
BASE = "https://github.com/vadimkalaida/zvirka/releases/download"

ZV_050 = UpdateTarget("zvirka", "passport", "0.5.0")
RK_FILES = ("m.gguf", "mm.gguf")
RK_050 = UpdateTarget("rukopys", "handwriting", "0.5.0", RK_FILES)


def sign(data: bytes) -> str:
    return _KEY.sign(data).hex()


def _pkg(url: str, size: int = 1000) -> dict:
    return {"parts": [{"url": url, "size": size}], "sha256": hashlib.sha256(b"x").hexdigest(),
            "size": size}  # fmt: skip


def make_manifest(program="zvirka", version="0.5.1", full_url=None, **extra) -> bytes:
    prefix = "zvirka" if program == "zvirka" else "rukopys"
    tag = "passport" if program == "zvirka" else "handwriting"
    url = full_url or f"{BASE}/{tag}-installer-{version}/{prefix}-setup-{version}.exe"
    body = {"program": program, "version": version, "built_from": "abc", "notes": "Нове",
            "model_id": None, "full": _pkg(url), "update": None, **extra}  # fmt: skip
    return json.dumps(body, ensure_ascii=False, sort_keys=True).encode()


def make_rukopys_manifest(version="0.5.1", model_id="66358cb18bb6") -> bytes:
    url = f"{BASE}/handwriting-installer-{version}/rukopys-update-{version}.exe"
    return make_manifest(program="rukopys", version=version, model_id=model_id,
                         update=_pkg(url, 500))  # fmt: skip


def serve(data: bytes, sig: str | None = None):
    """A fake fetch(): the signature for .sig URLs, the manifest otherwise."""
    sig = sign(data) if sig is None else sig

    def fetch(url: str) -> bytes | None:
        return sig.encode() if url.endswith(".sig") else data

    return fetch


def write_models(app_dir, model_id: str) -> None:
    m = app_dir / "models"
    m.mkdir(exist_ok=True)
    (m / "model_id.txt").write_text(model_id)
    for f in RK_FILES:
        (m / f).write_bytes(b"x")
