"""Entry point: GUI by default; `check` / `handwriting` / `--self-test` on the command line."""

from __future__ import annotations

import sys


def main() -> int:
    if len(sys.argv) > 1:
        from .cli import main as cli_main

        return cli_main(sys.argv[1:])
    from .ui.main_window import run_gui

    return run_gui()


if __name__ == "__main__":
    raise SystemExit(main())
