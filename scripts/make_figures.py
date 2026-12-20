"""Regenerate every static figure used in the README and analysis reports."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.visualization.charts import build_all  # noqa: E402


def main() -> None:
    for path in build_all():
        print(f"Figure written: {path}")


if __name__ == "__main__":
    main()
