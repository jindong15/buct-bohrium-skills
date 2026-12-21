#!/usr/bin/env python3
"""Thin wrapper delegating to the canonical root-level export_artwork.py."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from export_artwork import main, run_export  # noqa: E402, F401


if __name__ == "__main__":
    raise SystemExit(main())
