"""Where FlipPoint keeps its files."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
CACHE = Path(os.environ.get("FLIPPOINT_CACHE") or ROOT / ".cache")
