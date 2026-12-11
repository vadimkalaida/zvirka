"""Console output that survives Ukrainian text and emoji on any Windows code page."""

from __future__ import annotations

import sys


def setup_console() -> None:
    """Make Ukrainian text and ✅/❌ printable on any console.

    Windows consoles default to a legacy code page (cp1252/cp866) without Cyrillic or emoji,
    and print() then crashes with UnicodeEncodeError. Switch the console to UTF-8 and never
    crash on a character it still can't show.
    """
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.kernel32.SetConsoleOutputCP(65001)
        except Exception:  # no console attached, or API unavailable
            pass
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):  # None (windowed app) or not a text stream
            pass
