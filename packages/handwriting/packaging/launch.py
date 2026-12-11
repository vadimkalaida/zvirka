"""PyInstaller entry point of «Рукопис» (GUI by default, CLI when arguments are given)."""

from rukopys.__main__ import main

if __name__ == "__main__":
    raise SystemExit(main())
