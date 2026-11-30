"""Image loading and light preparation. Everything stays in memory (R17)."""

from __future__ import annotations

import io
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps

MAX_SIDE = 2400


class ImageLoadError(ValueError):
    pass


def load_image(source: str | Path | bytes) -> np.ndarray:
    """Load a file path or raw bytes as a BGR array, honoring EXIF orientation (phone photos)."""
    try:
        if isinstance(source, bytes):
            pil = Image.open(io.BytesIO(source))
        else:
            pil = Image.open(Path(source))
        pil = ImageOps.exif_transpose(pil)
        pil = pil.convert("RGB")
    except Exception as exc:  # PIL raises many types for bad/unsupported files
        raise ImageLoadError(str(exc)) from exc
    return limit_size(cv2.cvtColor(np.asarray(pil), cv2.COLOR_RGB2BGR))


def limit_size(img: np.ndarray, max_side: int = MAX_SIDE) -> np.ndarray:
    h, w = img.shape[:2]
    scale = max_side / max(h, w)
    if scale >= 1:
        return img
    return cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)


def rotate(img: np.ndarray, degrees: int) -> np.ndarray:
    if degrees % 360 == 0:
        return img
    code = {
        90: cv2.ROTATE_90_CLOCKWISE,
        180: cv2.ROTATE_180,
        270: cv2.ROTATE_90_COUNTERCLOCKWISE,
    }[degrees % 360]
    return cv2.rotate(img, code)


def crop_box(img: np.ndarray, box: tuple[float, float, float, float], pad: float = 0.25):
    """Crop an axis-aligned box with padding proportional to its height."""
    x0, y0, x1, y1 = box
    p = (y1 - y0) * pad
    h, w = img.shape[:2]
    xa, ya = max(0, int(x0 - p)), max(0, int(y0 - p))
    xb, yb = min(w, int(x1 + p)), min(h, int(y1 + p))
    return img[ya:yb, xa:xb]
