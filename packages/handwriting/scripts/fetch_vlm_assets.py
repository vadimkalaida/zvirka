"""Download + verify the offline AI handwriting assets into packaging/vlm/ (BUILD time only).

    uv run python scripts/fetch_vlm_assets.py [--windows-runtime] [--from-dir .models]

--from-dir: reuse already downloaded model files (verified by checksum) instead of downloading.
--windows-runtime: also fetch the llama.cpp Windows CPU build (for the Windows installer).
The app never downloads anything at runtime.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "packaging" / "vlm_assets.json"
DEST = ROOT / "packaging" / "vlm"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch(url: str, target: Path, expected: str, from_dir: Path | None) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and sha256(target) == expected:
        print(f"ok (cached)  {target.relative_to(ROOT)}")
        return
    local = from_dir / target.name if from_dir else None
    if local and local.exists():
        shutil.copyfile(local, target)
    else:
        print(f"downloading  {url}")
        req = urllib.request.Request(url, headers={"User-Agent": "zvirka-build"})
        with urllib.request.urlopen(req) as r, open(target, "wb") as out:
            shutil.copyfileobj(r, out, 1 << 20)
    got = sha256(target)
    if got != expected:
        target.unlink()
        raise SystemExit(f"CHECKSUM MISMATCH for {target.name}: {got} != {expected}")
    print(f"verified     {target.relative_to(ROOT)}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--windows-runtime", action="store_true")
    ap.add_argument("--from-dir", type=Path)
    args = ap.parse_args()
    m = json.loads(MANIFEST.read_text("utf-8"))
    for f in m["model"]["files"]:
        fetch(f["url"], DEST / f["path"], f["sha256"], args.from_dir)
    if args.windows_runtime:
        rt = m["runtime_windows"]
        zip_path = DEST / "llama-win-cpu-x64.zip"
        fetch(rt["url"], zip_path, rt["sha256"], None)
        out = DEST / rt["extract_to"]
        shutil.rmtree(out, ignore_errors=True)
        with zipfile.ZipFile(zip_path) as z:
            for name in z.namelist():
                base = Path(name).name
                if base.lower().endswith((".dll", ".exe")) and (
                    base.lower().endswith(".dll") or base == "llama-mtmd-cli.exe"
                ):
                    out.mkdir(parents=True, exist_ok=True)
                    (out / base).write_bytes(z.read(name))
        zip_path.unlink()
        print(f"extracted    {out.relative_to(ROOT)} ({len(list(out.iterdir()))} files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
