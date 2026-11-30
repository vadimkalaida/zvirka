"""PyInstaller entry point (GUI by default, CLI when arguments are given)."""

from passcheck.__main__ import main

if __name__ == "__main__":
    raise SystemExit(main())
