#!/usr/bin/env python3
"""Release tooling: publish a built installer plus the signed update manifest.

  publish_release.py model-id <vlm_assets.json>     print the AI model's id (12 hex chars)
  publish_release.py make-key                        one-time: new signing key (see below)
  publish_release.py publish --program rukopys --channel handwriting \\
        --tag-prefix handwriting-installer --title «Рукопис» \\
        --changes packages/handwriting/CHANGES_uk.txt [--model-id ID] [--force]
  (run `publish` in build/installer)

`publish` needs GITHUB_SHA, GH_REPO and UPDATE_SIGNING_KEY (64 hex chars) in the environment, and
`gh` logged in. It:
  1. refuses a version that is not newer than the channel's (unless --force);
  2. publishes release <tag-prefix>-<version> (installer as one .exe, or in parts under 2 GiB);
  3. builds + signs latest.json and uploads it to the fixed release <channel>-channel, which the
     programs' update button reads. The channel is updated last, so it never points at a
     release that doesn't exist yet.

make-key: writes the PUBLIC key into the repo (packages/core/.../update_public_key.txt) and
pipes the PRIVATE key straight into the GitHub secret UPDATE_SIGNING_KEY. It is printed nowhere
and stored nowhere else.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parents[1]
PUBLIC_KEY_FILE = (
    ROOT / "packages" / "core" / "src" / "zvirka_core" / "data" / "update_public_key.txt"
)
PART_BYTES = 1900 * 1024 * 1024  # a release file must be under 2 GiB
CHUNK = 1 << 20


# ------------------------------------------------------------------ pure helpers


def model_id(vlm_assets_path: Path) -> str:
    assets = json.loads(Path(vlm_assets_path).read_text(encoding="utf-8"))
    joined = "".join(f["sha256"] for f in assets["model"]["files"])
    return hashlib.sha256(joined.encode()).hexdigest()[:12]


def make_key() -> tuple[str, str]:
    """(private hex, public hex): raw 32-byte Ed25519 key halves."""
    key = Ed25519PrivateKey.generate()
    raw = serialization.Encoding.Raw
    priv = key.private_bytes(raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())
    pub = key.public_key().public_bytes(raw, serialization.PublicFormat.Raw)
    return priv.hex(), pub.hex()


def sign(data: bytes, private_hex: str) -> str:
    return Ed25519PrivateKey.from_private_bytes(bytes.fromhex(private_hex)).sign(data).hex()


def split_if_needed(exe: Path, part_bytes: int = PART_BYTES) -> list[Path]:
    """[exe] if it fits in one release file, else exe.part-00, exe.part-01, ... (exe is kept)."""
    if exe.stat().st_size <= part_bytes:
        return [exe]
    parts = []
    with open(exe, "rb") as f:
        i = 0
        while chunk := f.read(part_bytes):
            part = exe.with_name(f"{exe.name}.part-{i:02d}")
            part.write_bytes(chunk)
            parts.append(part)
            i += 1
    return parts


def _sha256(paths: list[Path]) -> str:
    h = hashlib.sha256()
    for p in paths:
        with open(p, "rb") as f:
            while chunk := f.read(CHUNK):
                h.update(chunk)
    return h.hexdigest()


def top_changes(changes_path: Path, version: str) -> str:
    """Text under the first '## <version>' heading of a CHANGES file."""
    lines = Path(changes_path).read_text(encoding="utf-8").splitlines()
    if not lines or lines[0].strip() != f"## {version}":
        raise SystemExit(f"{changes_path}: the first heading must be '## {version}'")
    body = []
    for line in lines[1:]:
        if line.startswith("## "):
            break
        body.append(line)
    return "\n".join(body).strip()


def _package(paths: list[Path], tag: str, repo: str) -> dict:
    base = f"https://github.com/{repo}/releases/download/{tag}"
    name = paths[0].name.split(".part-")[0]
    return {
        "parts": [{"url": f"{base}/{p.name}", "size": p.stat().st_size} for p in paths],
        "sha256": _sha256(paths),
        "size": sum(p.stat().st_size for p in paths),
        "name": name,
    }


def build_manifest(program, version, tag, repo, sha, notes, full, update, model_id):
    body = {
        "program": program,
        "version": version,
        "built_from": sha,
        "notes": notes,
        "model_id": model_id,
        "full": {k: v for k, v in _package(full, tag, repo).items() if k != "name"},
        "update": (
            {k: v for k, v in _package(update, tag, repo).items() if k != "name"}
            if update
            else None
        ),
    }
    return json.dumps(body, ensure_ascii=False, sort_keys=True, indent=1).encode("utf-8")


def is_publishable(current_manifest: bytes | None, version: str, force: bool) -> bool:
    if force or current_manifest is None:
        return True
    sys.path.insert(0, str(ROOT / "packages" / "core" / "src"))
    from zvirka_core.update_target import parse_version

    try:
        current = json.loads(current_manifest.decode("utf-8"))["version"]
        return parse_version(version) > parse_version(current)
    except (ValueError, KeyError, TypeError):
        return True  # a broken channel must not block the next release


# ------------------------------------------------------------------ publishing


def publish(*, program, channel, tag_prefix, title, changes, model_id, force, repo, sha,
            private_key, workdir, part_bytes=None, run: Callable = subprocess.run):  # fmt: skip
    workdir = Path(workdir)
    exe = next(workdir.glob(f"{program}-setup-*.exe"))
    version = exe.name.removeprefix(f"{program}-setup-").removesuffix(".exe")
    tag = f"{tag_prefix}-{version}"
    channel_tag = f"{channel}-channel"
    part_bytes = part_bytes or int(os.environ.get("PUBLISH_PART_BYTES", PART_BYTES))
    notes = top_changes(changes, version)

    current = run(["gh", "release", "download", channel_tag, "-p", "latest.json", "-O", "-"],
                  capture_output=True)  # fmt: skip
    current_bytes = current.stdout if current.returncode == 0 else None
    if not is_publishable(current_bytes, version, force):
        raise SystemExit(f"version {version} is not newer than the published one (use --force)")

    updates = list(workdir.glob(f"{program}-update-*.exe"))
    full = split_if_needed(exe, part_bytes)
    sha_file = workdir / f"{exe.name}.sha256"
    sha_file.write_text(f"{_sha256([exe])}  {exe.name}\n", encoding="utf-8")
    if len(full) == 1:
        release_notes = f"Built from {sha}. Download {exe.name} and run it."
    else:
        release_notes = (
            f"Built from {sha}. Download all files, then join: cat {exe.name}.part-* > {exe.name}"
        )

    run(["gh", "release", "delete", tag, "--yes", "--cleanup-tag"], capture_output=True)
    cmd = ["gh", "release", "create", tag, *(p.name for p in [*full, *updates, sha_file]),
           "--target", sha, "--title", f"{title} {version} — Windows installer",
           "--notes", release_notes]  # fmt: skip
    run(cmd, check=True, cwd=workdir)

    manifest = build_manifest(
        program, version, tag, repo, sha, notes, full, updates or None, model_id
    )
    (workdir / "latest.json").write_bytes(manifest)
    (workdir / "latest.json.sig").write_text(sign(manifest, private_key), encoding="ascii")

    if run(["gh", "release", "view", channel_tag], capture_output=True).returncode != 0:
        run(["gh", "release", "create", channel_tag, "--latest=false", "--title",
             f"{title}: update channel", "--notes",
             "The programs read latest.json from here. Do not edit."],
            check=True, cwd=workdir)  # fmt: skip
    run(["gh", "release", "upload", channel_tag, "latest.json", "latest.json.sig", "--clobber"],
        check=True, cwd=workdir)  # fmt: skip
    print(f"published {tag}; channel {channel_tag} now at {version}")


# ------------------------------------------------------------------ CLI


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("model-id")
    p.add_argument("assets", type=Path)
    sub.add_parser("make-key")
    p = sub.add_parser("publish")
    p.add_argument("--program", required=True, choices=["zvirka", "rukopys"])
    p.add_argument("--channel", required=True, choices=["passport", "handwriting"])
    p.add_argument("--tag-prefix", required=True)
    p.add_argument("--title", required=True)
    p.add_argument("--changes", required=True, type=Path)
    p.add_argument("--model-id")
    p.add_argument("--force", action="store_true")
    args = ap.parse_args(argv)

    if args.cmd == "model-id":
        print(model_id(args.assets))
    elif args.cmd == "make-key":
        priv, pub = make_key()
        subprocess.run(["gh", "secret", "set", "UPDATE_SIGNING_KEY"], input=priv.encode(),
                       check=True)  # fmt: skip
        PUBLIC_KEY_FILE.write_text(pub + "\n", encoding="utf-8")
        print(
            "private key stored as the GitHub secret UPDATE_SIGNING_KEY; "
            f"public key: {PUBLIC_KEY_FILE}"
        )
    else:
        publish(
            program=args.program, channel=args.channel, tag_prefix=args.tag_prefix,
            title=args.title, changes=args.changes.resolve(), model_id=args.model_id,
            force=args.force, repo=os.environ["GH_REPO"], sha=os.environ["GITHUB_SHA"],
            private_key=os.environ["UPDATE_SIGNING_KEY"], workdir=Path.cwd(),
        )  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
