"""Vercel function for /api/commute; logic lives in src/vercel_handler.py."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from vercel_handler import handler  # noqa: E402,F401
