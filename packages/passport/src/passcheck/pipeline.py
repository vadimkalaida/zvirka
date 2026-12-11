"""The single entry point shared by the GUI, the CLI and tests (identical results everywhere)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

import numpy as np

from .compare import compare
from .ds160 import extract_from_ocr, extract_from_text
from .models import CheckResult, Ds160Record
from .passport import read_passport


def run_check(
    engine,
    passport_image: np.ndarray,
    ds160_images: Sequence[np.ndarray] = (),
    ds160_text: str | None = None,
    today: date | None = None,
    deep: bool = False,
) -> CheckResult:
    ds = Ds160Record()
    for img in ds160_images:
        ds.merge(extract_from_ocr(engine.read(img)))
    if ds160_text and ds160_text.strip():
        ds.merge(extract_from_text(ds160_text))
    passport = read_passport(engine, passport_image, today, deep=deep)
    return compare(ds, passport)
