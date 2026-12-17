"""Network half of the updater: the ONLY code in the programs that may use the internet.

Imported lazily by the update button (never at program start): a check or a recognition must
never load this module. See docs/superpowers/specs/2026-12-17-update-button-design.md.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from .resources import bundled
from .update_target import UpdateTarget, installed_model_id, manifest_urls, parse_version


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
