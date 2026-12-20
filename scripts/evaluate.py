"""Root entrypoint forwarding to core/scripts/evaluate.py inside the locked core environment."""

from __future__ import annotations

import runpy
import sys
from pathlib import Path

TARGET = Path(__file__).resolve().parents[1] / "core" / "scripts" / "evaluate.py"

if __name__ == "__main__":
    sys.argv[0] = str(TARGET)
    runpy.run_path(str(TARGET), run_name="__main__")