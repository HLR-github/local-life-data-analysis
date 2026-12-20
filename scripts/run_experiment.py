"""Run the synthetic coupon A/B test and write reproducible result tables."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.analysis.ab_test import analyze_experiment  # noqa: E402
from src.config import TABLES_DIR  # noqa: E402


def main() -> None:
    result = analyze_experiment()
    TABLES_DIR.mkdir(parents=True, exist_ok=True)
    result["overview"].to_csv(TABLES_DIR / "experiment_group_metrics.csv", index=False, encoding="utf-8-sig")
    result["tests"].to_csv(TABLES_DIR / "ab_test_results.csv", index=False, encoding="utf-8-sig")
    result["balance"].to_csv(TABLES_DIR / "experiment_balance.csv", index=False, encoding="utf-8-sig")
    with open(TABLES_DIR / "experiment_randomization.json", "w", encoding="utf-8") as f:
        json.dump({"srm": result["srm"], "power": result["power"]}, f, ensure_ascii=False, indent=2)
    ov = result["overview"].set_index("group_name")
    print("A/B experiment analysis complete (synthetic data; ITT).")
    print(f"Invited users: control={int(ov.loc['control', 'invited_users'])}, treatment={int(ov.loc['treatment', 'invited_users'])}")
    print(f"Conversion: control={ov.loc['control', 'conversion_rate']:.2%} -> treatment={ov.loc['treatment', 'conversion_rate']:.2%}")
    print(f"Contribution profit per invited user: control={ov.loc['control', 'profit_per_invited_user']:.2f} -> treatment={ov.loc['treatment', 'profit_per_invited_user']:.2f}")
    print(f"SRM p={result['srm']['p_value']:.4f}; approx MDE at 80% power={result['power']['approx_mde_percentage_points']:.2f} pp")
    print(f"Tables -> {TABLES_DIR}")


if __name__ == "__main__":
    main()
