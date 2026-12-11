"""OCR validation spike (plan U1).

Usage:
    uv run python scripts/spike_ocr.py IMAGE [IMAGE ...] [--degrade]

Prints recognized lines with confidence and timing for each recognizer. With --degrade, also runs
synthetic phone-photo-like degradations (tilt, blur, JPEG, glare, perspective) of each image.
Runs fully offline. Do not commit outputs that contain real client data.
"""

from __future__ import annotations

import argparse
import sys
import time

import cv2
import numpy as np

from zvirka_core.ocr.engine import OcrEngine


def degrade_variants(img: np.ndarray) -> dict[str, np.ndarray]:
    h, w = img.shape[:2]
    out = {}
    m = cv2.getRotationMatrix2D((w / 2, h / 2), 4, 1.0)
    out["tilt4"] = cv2.warpAffine(img, m, (w, h), borderValue=(255, 255, 255))
    out["blur"] = cv2.GaussianBlur(img, (5, 5), 1.6)
    ok, enc = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 35])
    out["jpeg35"] = cv2.imdecode(enc, cv2.IMREAD_COLOR)
    glare = img.astype(np.float32)
    yy, xx = np.mgrid[0:h, 0:w]
    spot = np.exp(
        -(
            ((xx - w * 0.55) ** 2) / (2 * (w * 0.12) ** 2)
            + ((yy - h * 0.45) ** 2) / (2 * (h * 0.15) ** 2)
        )
    )
    glare += spot[..., None] * 160
    out["glare"] = np.clip(glare, 0, 255).astype(np.uint8)
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    dst = np.float32([[w * 0.04, h * 0.03], [w * 0.97, 0], [w, h], [0, h * 0.96]])
    out["perspective"] = cv2.warpPerspective(
        img, cv2.getPerspectiveTransform(src, dst), (w, h), borderValue=(200, 200, 200)
    )
    small = cv2.resize(img, (w // 2, h // 2), interpolation=cv2.INTER_AREA)
    out["half_res"] = small
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("images", nargs="+")
    ap.add_argument("--degrade", action="store_true")
    ap.add_argument("--recognizer", choices=["eslav", "en", "both"], default="both")
    args = ap.parse_args()

    t = time.time()
    engine = OcrEngine()
    print(f"engine load: {time.time() - t:.2f}s")
    recs = ["eslav", "en"] if args.recognizer == "both" else [args.recognizer]

    for path in args.images:
        img = cv2.imread(path)
        if img is None:
            print(f"!! cannot read {path}", file=sys.stderr)
            continue
        variants = {"original": img}
        if args.degrade:
            variants.update(degrade_variants(img))
        for vname, vimg in variants.items():
            for rec in recs:
                t = time.time()
                lines = engine.read(vimg, rec)
                print(f"\n== {path} [{vname}] rec={rec} {time.time() - t:.2f}s {len(lines)} lines")
                for ln in lines:
                    print(f"  {ln.confidence:.2f} [{int(ln.x0)},{int(ln.y0)}] {ln.text}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
