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


# ------------------------------------------------------------------ enhancement (deep scan)


def upscale_to_width(img: np.ndarray, width: int = 1800, max_side: int = MAX_SIDE) -> np.ndarray:
    h, w = img.shape[:2]
    if w >= width:
        return img
    scale = min(width / w, max_side / max(h, w))
    if scale <= 1:
        return img
    return cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_CUBIC)


def clahe(img: np.ndarray) -> np.ndarray:
    """Local contrast boost: helps dim photos and shadows across the page."""
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
    lum, a, b = cv2.split(lab)
    lum = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8)).apply(lum)
    return cv2.cvtColor(cv2.merge((lum, a, b)), cv2.COLOR_LAB2BGR)


def sharpen(img: np.ndarray, sigma: float = 1.2, amount: float = 1.0) -> np.ndarray:
    """Unsharp mask: helps mild focus/motion blur."""
    blurred = cv2.GaussianBlur(img, (0, 0), sigma)
    return cv2.addWeighted(img, 1 + amount, blurred, -amount, 0)


def _order_quad(pts: np.ndarray) -> np.ndarray:
    s, d = pts.sum(axis=1), np.diff(pts, axis=1).ravel()
    return np.array([pts[np.argmin(s)], pts[np.argmin(d)], pts[np.argmax(s)], pts[np.argmax(d)]],
                    np.float32)  # fmt: skip


def flatten_document(img: np.ndarray) -> np.ndarray | None:
    """Find the document page's four corners and warp it flat ("scan" a phone photo).

    Returns None when no clear page outline is found (e.g. white page on a white table).
    """
    h, w = img.shape[:2]
    scale = 900 / max(h, w)
    small = cv2.resize(img, (int(w * scale), int(h * scale))) if scale < 1 else img.copy()
    scale = min(scale, 1.0)
    gray = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), (5, 5), 0)
    edges = cv2.dilate(cv2.Canny(gray, 40, 130), np.ones((3, 3), np.uint8), iterations=2)
    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    area_img = small.shape[0] * small.shape[1]
    for c in sorted(contours, key=cv2.contourArea, reverse=True)[:5]:
        if cv2.contourArea(c) < 0.25 * area_img:
            break
        approx = cv2.approxPolyDP(c, 0.02 * cv2.arcLength(c, True), True)
        if len(approx) != 4 or not cv2.isContourConvex(approx):
            continue
        quad = _order_quad(approx.reshape(4, 2).astype(np.float32) / scale)
        tl, tr, br, bl = quad
        width = int(max(np.linalg.norm(tr - tl), np.linalg.norm(br - bl)))
        height = int(max(np.linalg.norm(bl - tl), np.linalg.norm(br - tr)))
        if width < 200 or height < 120 or not 1.1 < width / height < 2.2:
            continue  # not passport-page shaped
        dst = np.array([[0, 0], [width, 0], [width, height], [0, height]], np.float32)
        warped = cv2.warpPerspective(img, cv2.getPerspectiveTransform(quad, dst), (width, height))
        # Already essentially the whole image? Then flattening adds nothing.
        if width * height > 0.92 * w * h:
            return None
        return warped
    return None


def crop_to_text(img: np.ndarray, lines, margin: float = 0.06) -> np.ndarray | None:
    """Crop to the area that contains text (+margin): enlarges a small passport in a big photo."""
    if not lines:
        return None
    x0 = min(ln.x0 for ln in lines)
    y0 = min(ln.y0 for ln in lines)
    x1 = max(ln.x1 for ln in lines)
    y1 = max(ln.y1 for ln in lines)
    h, w = img.shape[:2]
    mx, my = (x1 - x0) * margin, (y1 - y0) * margin
    xa, ya = max(0, int(x0 - mx)), max(0, int(y0 - my))
    xb, yb = min(w, int(x1 + mx)), min(h, int(y1 + my))
    if (xb - xa) * (yb - ya) > 0.85 * w * h:
        return None  # text already fills the photo
    return img[ya:yb, xa:xb]
