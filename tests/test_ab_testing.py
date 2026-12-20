from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src.analysis.ab_test import analyze_experiment, two_proportion_test, welch_test


def test_two_proportion_test_with_known_hand_calculation() -> None:
    # p_t=.60, p_c=.50; pooled SE = sqrt(.55*.45*(1/100+1/100)) = .070356.
    out = two_proportion_test(60, 100, 50, 100)
    se = np.sqrt(0.55 * 0.45 * (1 / 100 + 1 / 100))
    z = 0.10 / se
    from scipy.stats import norm
    assert out["absolute_diff"] == pytest.approx(0.10)
    assert out["statistic"] == pytest.approx(z)
    # The returned SE is the unpooled one used for the confidence interval;
    # the test statistic itself uses the pooled null SE above.
    assert out["standard_error"] == pytest.approx(np.sqrt(0.6 * 0.4 / 100 + 0.5 * 0.5 / 100))
    assert out["p_value"] == pytest.approx(2 * (1 - norm.cdf(abs(z))))
    assert out["ci_low"] < 0.10 < out["ci_high"]
    # The 95% CI uses the unpooled variance, not the pooled null standard error.
    ci_se = np.sqrt(0.6 * 0.4 / 100 + 0.5 * 0.5 / 100)
    assert out["ci_high"] - out["ci_low"] == pytest.approx(2 * 1.96 * ci_se, rel=0.01)


def test_welch_test_is_directionally_correct_and_handles_zero_variance() -> None:
    result = welch_test(np.array([10.0, 12.0, 14.0, 16.0]), np.array([4.0, 6.0, 8.0, 10.0]))
    assert result["absolute_diff"] == pytest.approx(6.0)
    assert result["p_value"] < 0.05
    assert result["ci_low"] < 6.0 < result["ci_high"]
    constant = welch_test(np.array([5.0, 5.0, 5.0]), np.array([4.0, 4.0, 4.0]))
    assert constant["absolute_diff"] == pytest.approx(1.0)
    assert np.isnan(constant["p_value"]) or constant["p_value"] <= 1e-12


def test_experiment_assignments_are_one_row_per_user_with_both_arms(processed) -> None:
    a = processed["experiment_assignments"]
    assert len(a) == 4976
    assert a["user_id"].is_unique
    assert set(a["group"]) == {"treatment", "control"}
    assert a["group"].value_counts().to_dict() == {"treatment": 2489, "control": 2487}
    assert a["experiment_id"].nunique() == 1
    assert a["stratum"].nunique() >= 2
    eligible_ids = set(a["user_id"])
    # Eligibility is pre-registered and prior to assignment; no user is assigned twice.
    u = processed["users"].set_index("user_id").loc[sorted(eligible_ids)]
    assert (pd.to_datetime(u["signup_date"]) <= "2025-04-30").all()


def test_experiment_is_itt_and_never_conditions_on_paid_orders(processed) -> None:
    inputs = {
        "assignments": processed["experiment_assignments"],
        "orders": processed["orders"],
        "merchants": processed["merchants"],
        "users": processed["users"],
    }
    r = analyze_experiment(inputs)
    ov = r["overview"].set_index("group_name")
    assert int(ov.loc[["control", "treatment"], "invited_users"].sum()) == 4976
    assert int(ov.loc["control", "invited_users"]) == 2487
    assert int(ov.loc["treatment", "invited_users"]) == 2489
    assert (ov["converted_users"] <= ov["invited_users"]).all()
    assert (ov["conversion_rate"] <= 1).all()
    assert ov.loc["control", "conversion_rate"] == pytest.approx(1971 / 2487)
    assert ov.loc["treatment", "conversion_rate"] == pytest.approx(2119 / 2489)
    tests = r["tests"].set_index("metric")
    assert tests.loc["conversion_rate", "absolute_diff"] == pytest.approx(2119 / 2489 - 1971 / 2487)
    assert tests.loc["conversion_rate", "p_value"] < 0.05
    assert tests.loc["contribution_profit_per_invited_user", "absolute_diff"] < 0
    assert tests.loc["contribution_profit_per_invited_user", "significant_after_holm"]
    assert tests["p_value_holm"].notna().all()
    assert (tests["ci_low"] <= tests["absolute_diff"]).all()
    assert (tests["ci_high"] >= tests["absolute_diff"]).all()
    assert (tests["p_value_holm"] >= tests["p_value"] - 1e-15).all()
    assert r["srm"]["p_value"] > 0.05
    assert len(r["balance"]) == 3
    assert r["power"]["control_conversion"] > 0.7
