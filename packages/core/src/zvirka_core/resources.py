"""Where a file bundled with a package lives, in development and in the built app."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path


def bundled(package: str, *parts: str) -> Path:
    """Path of `parts` inside `package`.

    PyInstaller unpacks data files under sys._MEIPASS/<package>/…; in development they sit in
    the installed package's own directory.
    """
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base, package, *parts)
    spec = importlib.util.find_spec(package)
    if spec is None or not spec.submodule_search_locations:
        raise ModuleNotFoundError(package)
    return Path(next(iter(spec.submodule_search_locations)), *parts)
