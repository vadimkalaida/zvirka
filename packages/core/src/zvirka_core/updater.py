"""Network half of the updater: the ONLY code in the programs that may use the internet.

Imported lazily by the update button (never at program start): a check or a recognition must
never load this module. See docs/superpowers/specs/2026-12-17-update-button-design.md.
"""

from __future__ import annotations

import hashlib
import http.client
import json
import logging
import re
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from .resources import bundled
from .update_target import UpdateTarget, installed_model_id, manifest_urls, parse_version

log = logging.getLogger(__name__)

ALLOWED_HOSTS = frozenset(
    {"github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com"}
)
REQUIRE_HTTPS = True
MANIFEST_TIMEOUT = 15
READ_TIMEOUT = 30
ATTEMPTS = 10  # failures in a row, per part
CHUNK = 1 << 20


class UpdateError(Exception):
    """kind: offline | bad_signature | bad_manifest | bad_download | disk | cancelled"""

    def __init__(self, kind: str, detail: str = ""):
        super().__init__(f"{kind}: {detail}" if detail else kind)
        self.kind = kind


@dataclass(frozen=True)
class Part:
    url: str
    size: int


@dataclass(frozen=True)
class Package:
    parts: tuple[Part, ...]
    sha256: str
    size: int
    name: str  # file name of the joined installer


@dataclass(frozen=True)
class Manifest:
    program: str
    version: str
    notes: str
    model_id: str | None
    full: Package
    update: Package | None


def public_key_hex() -> str:
    path = bundled("zvirka_core", "data", "update_public_key.txt")
    return path.read_text(encoding="utf-8").strip()


def verify_signature(data: bytes, sig_hex: str, key_hex: str) -> bool:
    try:
        key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(key_hex))
        key.verify(bytes.fromhex(sig_hex.strip()), data)
    except (ValueError, InvalidSignature):
        return False
    return True


def _package(raw: object) -> Package:
    try:
        parts = tuple(Part(str(p["url"]), int(p["size"])) for p in raw["parts"])  # type: ignore[index]
        sha, size = str(raw["sha256"]), int(raw["size"])  # type: ignore[index]
    except (KeyError, TypeError, ValueError) as e:
        raise UpdateError("bad_manifest", "package") from e
    if not parts or sum(p.size for p in parts) != size or not re.fullmatch(r"[0-9a-f]{64}", sha):
        raise UpdateError("bad_manifest", "sizes or hash")
    if any(urlparse(p.url).scheme != "https" for p in parts):
        raise UpdateError("bad_manifest", "non-https url")
    name = re.sub(r"\.part-\d+$", "", urlparse(parts[0].url).path.rsplit("/", 1)[-1])
    return Package(parts, sha, size, name)


def parse_manifest(data: bytes, program: str) -> Manifest:
    try:
        raw = json.loads(data.decode("utf-8"))
        if raw["program"] != program:
            raise UpdateError("bad_manifest", "other program")
        parse_version(raw["version"])
        update = raw.get("update")
        return Manifest(
            program, raw["version"], str(raw.get("notes", "")), raw.get("model_id"),
            _package(raw["full"]), _package(update) if update else None,
        )  # fmt: skip
    except UpdateError:
        raise
    except (KeyError, TypeError, ValueError) as e:  # bad JSON, missing keys, bad version
        raise UpdateError("bad_manifest", type(e).__name__) from e


def check(target: UpdateTarget, fetch: Callable[[str], bytes | None] | None = None):
    """The manifest of a newer, correctly signed version, or None (no channel yet / up to date)."""
    fetch = fetch or globals()["fetch"]
    manifest_url, sig_url = manifest_urls(target.channel)
    sig = fetch(sig_url)
    data = fetch(manifest_url)
    if sig is None or data is None:
        return None
    if not verify_signature(data, sig.decode("ascii", "replace"), public_key_hex()):
        raise UpdateError("bad_signature")
    manifest = parse_manifest(data, target.program)
    if parse_version(manifest.version) <= parse_version(target.version):
        return None
    return manifest


def choose_package(manifest: Manifest, target: UpdateTarget, app_dir: Path | None) -> Package:
    """The small program-only installer when the installed AI model is the one the new version
    needs; otherwise the full installer."""
    if (
        manifest.update is not None
        and target.model_files
        and app_dir is not None
        and installed_model_id(app_dir, target.model_files) == manifest.model_id
    ):
        return manifest.update
    return manifest.full


# ------------------------------------------------------------------ network


def _check_url(url: str) -> None:
    u = urlparse(url)
    if (REQUIRE_HTTPS and u.scheme != "https") or u.hostname not in ALLOWED_HOSTS:
        raise UpdateError("bad_download", "host not allowed")


class _Redirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_opener = urllib.request.build_opener(_Redirects)


def _open(url: str, timeout: float, start: int = 0):
    _check_url(url)
    req = urllib.request.Request(url, headers={"User-Agent": "zvirka-updater"})
    if start:
        req.add_header("Range", f"bytes={start}-")
    return _opener.open(req, timeout=timeout)


def fetch(url: str) -> bytes | None:
    """GET a small file. None for 404 (no such release yet)."""
    try:
        with _open(url, MANIFEST_TIMEOUT) as r:
            return r.read(1 << 20)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise UpdateError("offline", f"http {e.code}") from e
    except (urllib.error.URLError, OSError) as e:
        raise UpdateError("offline", type(e).__name__) from e


BACKOFF = (2, 4, 8, 16, 30)  # seconds to wait after the 1st, 2nd, ... failure in a row


def _pause(cancel: threading.Event, seconds: float) -> None:
    cancel.wait(seconds)  # a cancel wakes it at once


def _size(path: Path) -> int:
    return path.stat().st_size if path.exists() else 0


def _fetch_part(part: Part, path: Path, done_before: int, total: int, progress, cancel) -> None:
    """Download one part, resuming after drops. Gives up only after ATTEMPTS failures IN A ROW
    (a failure that still made progress doesn't count), waiting a little longer each time."""
    failures = 0
    while True:
        have = _size(path)
        if have == part.size:
            return
        if have > part.size:
            path.unlink()
            have = 0
        if cancel.is_set():
            raise UpdateError("cancelled")
        before = have
        try:
            with _open(part.url, READ_TIMEOUT, have) as r:  # any error here or in read() is network
                if have and r.status != 206:  # server ignored Range: start over
                    have = 0
                try:
                    out = open(path, "ab" if have else "wb")
                except OSError as e:
                    raise UpdateError("disk", type(e).__name__) from e
                with out:
                    while chunk := r.read(CHUNK):
                        if cancel.is_set():
                            raise UpdateError("cancelled")
                        try:
                            out.write(chunk)
                        except OSError as e:
                            raise UpdateError("disk", type(e).__name__) from e
                        have += len(chunk)
                        progress(done_before + have, total)
        except UpdateError:
            raise
        except (OSError, http.client.HTTPException) as e:  # URLError, TLS, timeouts, resets
            log.info("part dropped (%s)", type(e).__name__)
        if _size(path) == part.size:
            return
        failures = 0 if _size(path) > before else failures + 1
        if failures >= ATTEMPTS:
            raise UpdateError("offline", "download kept failing")
        _pause(cancel, BACKOFF[min(max(failures, 1), len(BACKOFF)) - 1])


def download(
    package: Package, dest: Path, progress: Callable[[int, int], None], cancel: threading.Event
) -> Path:
    """Download all parts into `dest`, join them, verify size and SHA-256; return the exe path."""
    created: list[Path] = []
    try:
        dest.mkdir(parents=True, exist_ok=True)
        done = 0
        paths = []
        for i, part in enumerate(package.parts):
            path = dest / f"{package.name}.part-{i:02d}"
            created.append(path)
            _fetch_part(part, path, done, package.size, progress, cancel)
            paths.append(path)
            done += part.size
        exe = dest / package.name
        created.append(exe)
        h = hashlib.sha256()
        with open(exe, "wb") as out:
            for path in paths:
                with open(path, "rb") as f:
                    while chunk := f.read(CHUNK):
                        h.update(chunk)
                        out.write(chunk)
        for path in paths:
            path.unlink()
        if exe.stat().st_size != package.size or h.hexdigest() != package.sha256:
            raise UpdateError("bad_download", "checksum")
        return exe
    except OSError as e:
        for p in created:
            p.unlink(missing_ok=True)
        raise UpdateError("disk", type(e).__name__) from e
    except UpdateError as e:
        if e.kind not in ("offline", "cancelled"):  # keep finished parts: the retry resumes
            for p in created:
                p.unlink(missing_ok=True)
        raise


INSTALLER_FLAGS = (
    "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/NOCANCEL", "/CLOSEAPPLICATIONS", "/RELAUNCH",
)  # fmt: skip


def launch_installer(exe: Path) -> None:
    """Start the verified installer detached; the caller then quits the program."""
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    subprocess.Popen([str(exe), *INSTALLER_FLAGS], creationflags=flags, close_fds=True)
