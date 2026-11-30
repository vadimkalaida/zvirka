"""Bundled, fully offline OCR built directly on ONNX Runtime.

Pipeline (PaddleOCR PP-OCRv5 mobile models, official ONNX exports):
  1. detector  -> probability map of text pixels -> text-line quadrilaterals (DB post-process)
  2. recognizer -> per-timestep character probabilities for each cropped line -> CTC decode

Models are loaded from explicit local paths only. Nothing here ever touches the network.
"""

from __future__ import annotations

import math
import os
import sys
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort
import pyclipper

RECOGNIZERS = ("eslav", "en")


def default_models_dir() -> Path:
    """Models live next to this file; PyInstaller unpacks them under sys._MEIPASS."""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base) / "passcheck" / "ocr" / "models"
    return Path(__file__).resolve().parent / "models"


class ModelMissingError(RuntimeError):
    """A bundled model file is missing; we never try to download a replacement."""


@dataclass(frozen=True)
class OcrLine:
    text: str
    box: tuple[float, float, float, float]  # x0, y0, x1, y1 (axis-aligned bounds)
    confidence: float

    @property
    def x0(self) -> float:
        return self.box[0]

    @property
    def y0(self) -> float:
        return self.box[1]

    @property
    def x1(self) -> float:
        return self.box[2]

    @property
    def y1(self) -> float:
        return self.box[3]

    @property
    def cx(self) -> float:
        return (self.box[0] + self.box[2]) / 2

    @property
    def cy(self) -> float:
        return (self.box[1] + self.box[3]) / 2

    @property
    def height(self) -> float:
        return self.box[3] - self.box[1]


def _session(path: Path, threads: int) -> ort.InferenceSession:
    if not path.is_file():
        raise ModelMissingError(f"Bundled OCR model is missing: {path}")
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = threads
    opts.inter_op_num_threads = 1
    opts.log_severity_level = 3
    return ort.InferenceSession(str(path), sess_options=opts, providers=["CPUExecutionProvider"])


def _load_dict(path: Path) -> list[str]:
    if not path.is_file():
        raise ModelMissingError(f"Bundled OCR dictionary is missing: {path}")
    chars = path.read_text(encoding="utf-8").split("\n")
    if chars and chars[-1] == "":
        chars.pop()
    # CTC: index 0 is "blank"; PaddleOCR appends a space character at the end.
    return ["<blank>", *chars, " "]


class OcrEngine:
    """Thread-compatible for sequential use; create once and reuse (model load is the slow part)."""

    # Detector post-processing (values from the model's inference.yml)
    DET_THRESH = 0.3
    DET_BOX_THRESH = 0.6
    DET_UNCLIP = 1.5
    DET_MAX_SIDE = 1920
    REC_HEIGHT = 48
    REC_MIN_WIDTH = 320
    REC_BATCH = 8

    def __init__(self, models_dir: Path | None = None, threads: int | None = None):
        root = Path(models_dir) if models_dir else default_models_dir()
        threads = threads or max(1, min(os.cpu_count() or 4, 8))
        self._det = _session(root / "det" / "inference.onnx", threads)
        self._rec: dict[str, ort.InferenceSession] = {}
        self._chars: dict[str, list[str]] = {}
        for name in RECOGNIZERS:
            self._rec[name] = _session(root / f"rec_{name}" / "inference.onnx", threads)
            self._chars[name] = _load_dict(root / f"rec_{name}" / "dict.txt")

    # ------------------------------------------------------------------ public API

    def read(self, image_bgr: np.ndarray, recognizer: str = "eslav") -> list[OcrLine]:
        """Detect and recognize all text lines, sorted top-to-bottom, left-to-right."""
        quads = self.detect(image_bgr)
        if not quads:
            return []
        crops = [_crop_quad(image_bgr, q) for q in quads]
        results = self.recognize(crops, recognizer)
        lines = []
        for quad, (text, conf) in zip(quads, results, strict=True):
            text = text.strip()
            if not text:
                continue
            xs, ys = quad[:, 0], quad[:, 1]
            lines.append(
                OcrLine(
                    text, (float(xs.min()), float(ys.min()), float(xs.max()), float(ys.max())), conf
                )
            )
        return sort_lines(lines)

    def detect(self, image_bgr: np.ndarray) -> list[np.ndarray]:
        h, w = image_bgr.shape[:2]
        if h < 8 or w < 8:
            return []
        scale = min(1.0, self.DET_MAX_SIDE / max(h, w))
        nh = max(32, int(round(h * scale / 32)) * 32)
        nw = max(32, int(round(w * scale / 32)) * 32)
        resized = cv2.resize(image_bgr, (nw, nh))
        x = resized.astype(np.float32) / 255.0
        x = (x - np.array([0.485, 0.456, 0.406], np.float32)) / np.array(
            [0.229, 0.224, 0.225], np.float32
        )
        x = x.transpose(2, 0, 1)[None]
        pred = self._det.run(None, {self._det.get_inputs()[0].name: x})[0][0, 0]
        return self._db_postprocess(pred, w / nw, h / nh, w, h)

    def recognize(
        self, crops: list[np.ndarray], recognizer: str = "eslav"
    ) -> list[tuple[str, float]]:
        """Recognize single-line crops (BGR). Returns (text, mean confidence) per crop."""
        if recognizer not in self._rec:
            raise ValueError(f"Unknown recognizer {recognizer!r}")
        sess, chars = self._rec[recognizer], self._chars[recognizer]
        out: list[tuple[str, float] | None] = [None] * len(crops)
        order = sorted(
            range(len(crops)), key=lambda i: crops[i].shape[1] / max(1, crops[i].shape[0])
        )
        for start in range(0, len(order), self.REC_BATCH):
            idx = order[start : start + self.REC_BATCH]
            ratios = [crops[i].shape[1] / max(1, crops[i].shape[0]) for i in idx]
            width = max(self.REC_MIN_WIDTH, int(math.ceil(self.REC_HEIGHT * max(ratios))))
            batch = np.zeros((len(idx), 3, self.REC_HEIGHT, width), np.float32)
            for j, i in enumerate(idx):
                batch[j] = _rec_preprocess(crops[i], self.REC_HEIGHT, width)
            probs = sess.run(None, {sess.get_inputs()[0].name: batch})[0]
            for j, i in enumerate(idx):
                out[i] = _ctc_decode(probs[j], chars)
        return [o if o is not None else ("", 0.0) for o in out]

    # ------------------------------------------------------------------ internals

    def _db_postprocess(self, pred, sx, sy, w, h) -> list[np.ndarray]:
        bitmap = (pred > self.DET_THRESH).astype(np.uint8)
        contours, _ = cv2.findContours(bitmap, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        quads = []
        for contour in contours[:1000]:
            box, side = _min_box(contour)
            if side < 3:
                continue
            if _box_score(pred, contour) < self.DET_BOX_THRESH:
                continue
            expanded = _unclip(box, self.DET_UNCLIP)
            if expanded is None:
                continue
            box, side = _min_box(expanded)
            if side < 5:
                continue
            box[:, 0] = np.clip(box[:, 0] * sx, 0, w - 1)
            box[:, 1] = np.clip(box[:, 1] * sy, 0, h - 1)
            quads.append(box.astype(np.float32))
        return quads


def sort_lines(lines: list[OcrLine]) -> list[OcrLine]:
    """Reading order: rows (by vertical overlap), then left-to-right."""
    lines = sorted(lines, key=lambda ln: (ln.cy, ln.x0))
    rows: list[list[OcrLine]] = []
    for ln in lines:
        if rows:
            ref = rows[-1][0]
            if abs(ln.cy - ref.cy) < 0.5 * min(ln.height, ref.height):
                rows[-1].append(ln)
                continue
        rows.append([ln])
    return [ln for row in rows for ln in sorted(row, key=lambda r: r.x0)]


def _order_points(pts: np.ndarray) -> np.ndarray:
    pts = pts[np.argsort(pts[:, 0])]
    left, right = pts[:2], pts[2:]
    tl, bl = left[np.argsort(left[:, 1])]
    tr, br = right[np.argsort(right[:, 1])]
    return np.array([tl, tr, br, bl], np.float32)


def _min_box(contour) -> tuple[np.ndarray, float]:
    rect = cv2.minAreaRect(np.asarray(contour, np.float32).reshape(-1, 2))
    return _order_points(cv2.boxPoints(rect)), min(rect[1])


def _box_score(pred: np.ndarray, contour) -> float:
    h, w = pred.shape
    pts = contour.reshape(-1, 2)
    x0, x1 = np.clip([pts[:, 0].min(), pts[:, 0].max()], 0, w - 1)
    y0, y1 = np.clip([pts[:, 1].min(), pts[:, 1].max()], 0, h - 1)
    mask = np.zeros((y1 - y0 + 1, x1 - x0 + 1), np.uint8)
    cv2.fillPoly(mask, [(pts - [x0, y0]).astype(np.int32)], 1)
    return float(cv2.mean(pred[y0 : y1 + 1, x0 : x1 + 1], mask)[0])


def _unclip(box: np.ndarray, ratio: float):
    area = cv2.contourArea(box)
    length = cv2.arcLength(box, True)
    if length == 0:
        return None
    distance = area * ratio / length
    offset = pyclipper.PyclipperOffset()
    offset.AddPath(box.astype(np.int64).tolist(), pyclipper.JT_ROUND, pyclipper.ET_CLOSEDPOLYGON)
    expanded = offset.Execute(distance)
    if len(expanded) != 1:
        return None
    return np.array(expanded[0], np.float32)


def _crop_quad(img: np.ndarray, quad: np.ndarray) -> np.ndarray:
    w = int(max(np.linalg.norm(quad[0] - quad[1]), np.linalg.norm(quad[2] - quad[3])))
    h = int(max(np.linalg.norm(quad[0] - quad[3]), np.linalg.norm(quad[1] - quad[2])))
    w, h = max(w, 1), max(h, 1)
    dst = np.array([[0, 0], [w, 0], [w, h], [0, h]], np.float32)
    m = cv2.getPerspectiveTransform(quad.astype(np.float32), dst)
    crop = cv2.warpPerspective(
        img, m, (w, h), borderMode=cv2.BORDER_REPLICATE, flags=cv2.INTER_CUBIC
    )
    if h / w >= 1.5:
        crop = np.rot90(crop)
    return crop


def _rec_preprocess(crop: np.ndarray, height: int, width: int) -> np.ndarray:
    h, w = crop.shape[:2]
    nw = min(width, max(1, int(math.ceil(height * w / max(1, h)))))
    resized = cv2.resize(crop, (nw, height)).astype(np.float32)
    resized = (resized / 255.0 - 0.5) / 0.5
    out = np.zeros((3, height, width), np.float32)
    out[:, :, :nw] = resized.transpose(2, 0, 1)
    return out


def _ctc_decode(probs: np.ndarray, chars: list[str]) -> tuple[str, float]:
    idx = probs.argmax(axis=1)
    conf = probs.max(axis=1)
    keep = np.ones(len(idx), bool)
    keep[1:] = idx[1:] != idx[:-1]
    keep &= idx != 0
    sel = idx[keep]
    if len(sel) == 0:
        return "", 0.0
    text = "".join(chars[i] if i < len(chars) else "" for i in sel)
    return text, float(conf[keep].mean())
