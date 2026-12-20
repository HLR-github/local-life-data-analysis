from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture(scope="session")
def processed() -> dict[str, pd.DataFrame]:
    """The deterministic, cleaned project tables (read once for the test session)."""
    base = ROOT / "data" / "processed"
    return {
        name: pd.read_csv(base / f"{name}.csv")
        for name in (
            "users", "merchants", "products", "orders", "order_items", "delivery",
            "marketing_campaigns", "experiments", "experiment_assignments",
        )
    }
