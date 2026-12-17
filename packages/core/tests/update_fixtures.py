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


# ------------------------------------------------------------------ fake download server
import threading  # noqa: E402
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer  # noqa: E402

from zvirka_core.updater import Package, Part  # noqa: E402


class FakeServer:
    """127.0.0.1 server: honours Range, can drop the connection mid-body, can redirect."""

    def __init__(self):
        self.payload = b""
        self.requests: list = []
        self._drop_bytes = 0
        self._drop_times = 0
        self._redirect: str | None = None
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):  # noqa: N802
                outer.requests.append(self)
                if outer._redirect:
                    self.send_response(302)
                    self.send_header("Location", outer._redirect)
                    self.end_headers()
                    return
                data = outer.payload
                part = int(self.path.rsplit("/", 1)[-1])
                n = outer.part_size
                data = data[part * n : (part + 1) * n]
                start = 0
                rng = self.headers.get("Range")
                if rng:
                    start = int(rng.split("=")[1].split("-")[0])
                    self.send_response(206)
                else:
                    self.send_response(200)
                body = data[start:]
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if outer._drop_times > 0:
                    outer._drop_times -= 1
                    self.wfile.write(body[: outer._drop_bytes])
                    self.wfile.flush()
                    self.connection.close()
                    return
                self.wfile.write(body)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    part_size = 1

    def drop_after(self, bytes_: int, times: int) -> None:
        self._drop_bytes, self._drop_times = bytes_, times

    def redirect_to(self, url: str) -> None:
        self._redirect = url

    def package(self, size: int, parts: int = 1, name: str = "zvirka-setup-0.5.1.exe") -> Package:
        self.payload = bytes((i * 7) % 251 for i in range(size))
        self.part_size = -(-size // parts)
        chunks = [self.payload[i * self.part_size : (i + 1) * self.part_size] for i in range(parts)]
        urls = [f"http://127.0.0.1:{self.port}/{name}.part-{i:02d}/{i}" for i in range(parts)]
        if parts == 1:
            urls = [f"http://127.0.0.1:{self.port}/{name}/0"]
        return Package(
            tuple(Part(u, len(c)) for u, c in zip(urls, chunks, strict=True)),
            hashlib.sha256(self.payload).hexdigest(), size, name,
        )  # fmt: skip

    def close(self):
        self.httpd.shutdown()
