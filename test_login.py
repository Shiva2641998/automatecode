"""Backward-compatible login check — use `python main.py` instead."""

from main import main

if __name__ == "__main__":
    raise SystemExit(main())
