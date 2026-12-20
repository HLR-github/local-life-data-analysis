from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src.metrics.core import (
    cohort_retention,
    delivery_kpis,
    order_kpis,
    repurchase_kpis,
    rfm_scores,
    rfm_segment_summary,
)


def mini_orders() -> pd.DataFrame:
    return pd.DataFrame(
        [
            # user, status, date, original, paid, refund
            ("u1", "completed", "2025-01-05", 100.0, 90.0, 0.0),
            ("u1", "completed", "2025-02-07", 80.0, 70.0, 0.0),
            ("u2", "completed", "2025-01-09", 50.0, 45.0, 0.0),
            ("u2", "refunded", "2025-03-10", 60.0, 55.0, 55.0),
            ("u3", "completed", "2025-02-11", 30.0, 25.0, 0.0),
            ("u4", "cancelled", "2025-01-12", 200.0, 0.0, 0.0),
        ],
        columns=["user_id", "status", "order_date", "original_amount", "paid_amount", "refund_amount"],
    ).assign(
        order_id=lambda d: [f"o{i}" for i in range(len(d))],
        merchant_id=["m1", "m2", "m1", "m2", "m1", "m2"],
        discount_amount=[10, 10, 5, 5, 5, 0],
        net_paid_amount=lambda d: d.paid_amount - d.refund_amount,
        refunded_flag=lambda d: d.status == "refunded",
    )


def test_order_kpis_respect_status_and_do_not_sum_cancelled() -> None:
    k = order_kpis(mini_orders())
    assert k["total_orders"] == 6
    assert k["paid_orders"] == 5
    assert k["cancelled_orders"] == 1
    assert k["refunded_orders"] == 1
    assert k["gmv"] == pytest.approx(320.0)  # excludes the cancelled 200
    assert k["paid_amount"] == pytest.approx(285.0)
    assert k["net_paid_amount"] == pytest.approx(230.0)
    assert k["refund_amount"] == pytest.approx(55.0)
    assert k["aov"] == pytest.approx(285.0 / 5)
    assert k["cancel_rate"] == pytest.approx(1 / 6)
    assert k["refund_rate"] == pytest.approx(1 / 5)
    assert k["paying_users"] == 3
    assert k["active_merchants"] == 2
    assert k["avg_paid_orders_per_active_merchant"] == pytest.approx(2.5)


def test_order_kpis_empty_inputs_return_nan_not_zero_division() -> None:
    empty = mini_orders().iloc[0:0]
    k = order_kpis(empty)
    assert k["total_orders"] == 0
    assert np.isnan(k["aov"]) and np.isnan(k["cancel_rate"])


def test_repurchase_rate_uses_paying_users_as_denominator() -> None:
    k = repurchase_kpis(mini_orders())
    # u1: 2 paid orders; u2: 2 paid orders (one later refunded but still paid);
    # u3: one order; u4 only cancelled and must be excluded.
    assert k["paying_users"] == 3
    assert k["repeat_buyers"] == 2
    assert k["repurchase_rate"] == pytest.approx(2 / 3)
    assert k["avg_paid_orders_per_buyer"] == pytest.approx(5 / 3)
    assert k["repeat_buyer_paid_share"] == pytest.approx((160 + 100) / 285.0)


def test_cohort_retention_from_first_paid_order_month() -> None:
    out = cohort_retention(mini_orders()).set_index(["cohort_month", "month_index"])
    # Jan cohort u1/u2: both return in M0, u1 in Feb, u2 in Mar.
    assert out.loc[(pd.Timestamp("2025-01-01"), 0), "cohort_size"] == 2
    assert out.loc[(pd.Timestamp("2025-01-01"), 0), "retention_rate"] == pytest.approx(1.0)
    assert out.loc[(pd.Timestamp("2025-01-01"), 1), "retention_rate"] == pytest.approx(0.5)
    assert out.loc[(pd.Timestamp("2025-01-01"), 2), "retention_rate"] == pytest.approx(0.5)
    # Feb cohort has only u3; Mar is the last observed month, so no M2 is invented.
    assert out.loc[(pd.Timestamp("2025-02-01"), 0), "cohort_size"] == 1
    assert out.loc[(pd.Timestamp("2025-02-01"), 1), "retained_users"] == 0
    assert len(out) == 5
    assert out.loc[(pd.Timestamp("2025-02-01"), 1), "retention_rate"] == 0


def test_delivery_kpis_late_is_strictly_greater_than_promised() -> None:
    d = pd.DataFrame({
        "actual_minutes": [10, 20, 40, 15],
        "promised_minutes": [15, 15, 30, 15],
        "distance_km": [1.0, 2.0, 3.0, 1.5],
    })
    k = delivery_kpis(d)
    # 20 > 15 and 40 > 30 are late; actual == promised is on time.
    assert k["late_orders"] == 2
    assert k["late_rate"] == pytest.approx(0.5)
    assert k["avg_delay_minutes_when_late"] == pytest.approx((5 + 10) / 2)
    assert k["avg_delay_minutes_per_delivery"] == pytest.approx(15 / 4)
    assert k["avg_actual_minutes"] == pytest.approx(85 / 4)


def test_ntile_sizes_match_sql_when_n_is_not_divisible_by_four() -> None:
    # Six users with paid-order counts 1..6. SQL NTILE(4) buckets are 2,2,1,1,
    # not an equal-width split that gives the extra rows to the last bucket.
    users = pd.DataFrame({"user_id": [f"u{i}" for i in range(1, 7)], "city": ["Beijing"] * 6,
                          "age_group": ["25-30"] * 6, "income_band": ["medium"] * 6,
                          "acquisition_channel": ["organic"] * 6})
    rows = []
    for i in range(1, 7):
        for j in range(i):
            rows.append({"user_id": f"u{i}", "order_id": f"o{i}_{j}", "status": "completed",
                         "order_date": f"2025-06-{10+j:02d}", "paid_amount": float(i)})
    scored = rfm_scores(users, pd.DataFrame(rows)).set_index("user_id")
    assert scored["f_score"].to_dict() == {"u1": 1, "u2": 1, "u3": 2, "u4": 2, "u5": 3, "u6": 4}
    assert scored["rfm_total"].between(3, 12).all()
    assert scored.groupby("value_segment")["paid_amount"].sum().sum() == scored["paid_amount"].sum()
    summary = rfm_segment_summary(scored.reset_index())
    assert summary["user_share"].sum() == pytest.approx(1.0)
    assert summary["paid_amount_share"].sum() == pytest.approx(1.0)


def test_rfm_as_of_is_time_aware_and_does_not_leak_future_orders() -> None:
    users = pd.DataFrame({"user_id": ["u1", "u2"], "city": ["Beijing", "Shanghai"],
                          "age_group": ["25-30", "18-24"], "income_band": ["medium", "low"],
                          "acquisition_channel": ["organic", "referral"]})
    orders = pd.DataFrame([
        {"user_id": "u1", "order_id": "o1", "status": "completed", "order_date": "2025-01-10", "paid_amount": 20.0},
        {"user_id": "u1", "order_id": "o2", "status": "completed", "order_date": "2025-06-10", "paid_amount": 30.0},
        {"user_id": "u2", "order_id": "o3", "status": "completed", "order_date": "2025-01-20", "paid_amount": 10.0},
    ])
    early = rfm_scores(users, orders, as_of="2025-01-31").set_index("user_id")
    late = rfm_scores(users, orders, as_of="2025-06-30").set_index("user_id")
    assert early.loc["u1", "paid_orders"] == 1
    assert early.loc["u1", "last_paid_date"] == pd.Timestamp("2025-01-10")
    assert int(early.loc["u1", "recency_days"]) == 21
    assert late.loc["u1", "paid_orders"] == 2
    assert late.loc["u1", "paid_amount"] == pytest.approx(50.0)
    assert (early["last_paid_date"] <= pd.Timestamp("2025-01-31")).all()
