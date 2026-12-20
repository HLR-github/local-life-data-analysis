"""Core business metric calculations in Pandas (the Python source of truth).

The same metric definitions are implemented in SQL for cross-validation:
  * order-level and amount metrics aggregate ``orders`` only (no item fan-out);
  * "paid" = completed or refunded; cancelled orders never enter GMV/paid amount;
  * GMV is pre-discount, pre-refund original amount; paid_amount is consumer
    paid (before refund); net_paid_amount is after refund;
  * AOV = paid_amount (before refund) / paid order count;
  * cohort retention is indexed by first PAID order month, not signup month.
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

PAID_STATUSES = ("completed", "refunded")


def _paid_mask(orders: pd.DataFrame) -> pd.Series:
    return orders["status"].isin(PAID_STATUSES)


def order_kpis(orders: pd.DataFrame) -> dict[str, Any]:
    """Platform/order KPIs from the orders table only (fan-out safe)."""
    df = orders
    paid = df.loc[_paid_mask(df)]
    total_orders = int(len(df))
    paid_orders = int(len(paid))
    cancelled_orders = int((df["status"] == "cancelled").sum())
    gmv = float(paid["original_amount"].sum())
    paid_amount = float(paid["paid_amount"].sum())
    net_paid_amount = float(paid["net_paid_amount"].sum())
    refund_amount = float(paid["refund_amount"].sum())
    refunded_orders = int((df["status"] == "refunded").sum())
    paying_users = int(paid["user_id"].nunique())
    active_merchants = int(paid["merchant_id"].nunique())
    total_discount = float(paid["discount_amount"].sum())
    return {
        "total_orders": total_orders,
        "paid_orders": paid_orders,
        "completed_orders": int((df["status"] == "completed").sum()),
        "refunded_orders": refunded_orders,
        "cancelled_orders": cancelled_orders,
        "gmv": gmv,
        "paid_amount": paid_amount,
        "net_paid_amount": net_paid_amount,
        "refund_amount": refund_amount,
        "total_discount": total_discount,
        "aov": paid_amount / paid_orders if paid_orders else np.nan,
        "arppu": paid_amount / paying_users if paying_users else np.nan,
        "cancel_rate": cancelled_orders / total_orders if total_orders else np.nan,
        "refund_rate": refunded_orders / paid_orders if paid_orders else np.nan,
        "paying_users": paying_users,
        "active_merchants": active_merchants,
        "avg_paid_orders_per_active_merchant": paid_orders / active_merchants if active_merchants else np.nan,
    }


def delivery_kpis(delivery: pd.DataFrame) -> dict[str, Any]:
    """Fulfillment metrics from the delivery table (one row per delivered order)."""
    actual = delivery["actual_minutes"].astype(float)
    promised = delivery["promised_minutes"].astype(float)
    late = actual > promised
    delay_when_late = (actual - promised)[late]
    return {
        "deliveries": int(len(delivery)),
        "avg_actual_minutes": float(actual.mean()),
        "avg_promised_minutes": float(promised.mean()),
        "avg_distance_km": float(delivery["distance_km"].mean()),
        "median_actual_minutes": float(actual.median()),
        "p90_actual_minutes": float(actual.quantile(0.90)),
        "p95_actual_minutes": float(actual.quantile(0.95)),
        "late_orders": int(late.sum()),
        "late_rate": float(late.mean()),
        "avg_delay_minutes_when_late": float(delay_when_late.mean()) if late.any() else 0.0,
        "avg_delay_minutes_per_delivery": float((actual - promised).clip(lower=0).sum() / len(delivery)),
    }


def repurchase_kpis(orders: pd.DataFrame) -> dict[str, Any]:
    """Period repurchase rate; one row per paying user before any ratio."""
    paid = orders.loc[_paid_mask(orders)]
    per_user = paid.groupby("user_id", as_index=False).agg(
        paid_orders=("order_id", "count"), paid_amount=("paid_amount", "sum")
    )
    repeat = per_user["paid_orders"] >= 2
    total_paid = per_user["paid_amount"].sum()
    return {
        "paying_users": int(len(per_user)),
        "repeat_buyers": int(repeat.sum()),
        "repurchase_rate": float(repeat.mean()) if len(per_user) else np.nan,
        "avg_paid_orders_per_buyer": float(per_user["paid_orders"].mean()),
        "avg_paid_amount_per_buyer": float(per_user["paid_amount"].mean()),
        "repeat_buyer_avg_paid_amount": float(per_user.loc[repeat, "paid_amount"].mean()) if repeat.any() else np.nan,
        "total_paid_amount": float(total_paid),
        "repeat_buyer_paid_share": float(per_user.loc[repeat, "paid_amount"].sum() / total_paid) if total_paid else np.nan,
    }


def cohort_retention(orders: pd.DataFrame) -> pd.DataFrame:
    """Monthly first-paid-order cohort retention, M0..last observed month.

    A user belongs to the month of their first paid order. M+k retention is the
    share of that cohort with >=1 paid order in natural month k after cohort.
    Only cohort-month cells observable within the data window are returned.
    """
    df = orders.loc[_paid_mask(orders), ["user_id", "order_date"]].copy()
    df["order_date"] = pd.to_datetime(df["order_date"])
    df["month"] = df["order_date"].dt.to_period("M")
    first = df.groupby("user_id")["month"].min().rename("cohort_month").reset_index()
    cohorted = df.drop_duplicates(["user_id", "month"]).merge(first, on="user_id")
    cohorted["month_index"] = (cohorted["month"].dt.year - cohorted["cohort_month"].dt.year) * 12 + (
        cohorted["month"].dt.month - cohorted["cohort_month"].dt.month
    )
    sizes = first.groupby("cohort_month").size().rename("cohort_size").reset_index()
    last_month = df["month"].max()
    rows: list[dict[str, Any]] = []
    for _, r in sizes.iterrows():
        max_index = (last_month.year - r["cohort_month"].year) * 12 + (last_month.month - r["cohort_month"].month)
        for k in range(0, int(max_index) + 1):
            retained = int(((cohorted["cohort_month"] == r["cohort_month"]) & (cohorted["month_index"] == k)).sum())
            rows.append(
                {
                    "cohort_month": r["cohort_month"].to_timestamp(),
                    "month_index": k,
                    "cohort_size": int(r["cohort_size"]),
                    "retained_users": retained,
                    "retention_rate": retained / int(r["cohort_size"]) if r["cohort_size"] else np.nan,
                }
            )
    return pd.DataFrame(rows).sort_values(["cohort_month", "month_index"]).reset_index(drop=True)


def _ntile_score(sort_key: pd.Series, ascending: bool) -> pd.Series:
    """Reproduce SQL NTILE(4) under the same deterministic row ordering.

    SQL assigns the first ``n % 4`` buckets one extra row. This differs from a
    naive ``floor(i * 4 / n)`` split at the 2nd/3rd bucket boundary when n is
    not divisible by four, so build the bucket sizes explicitly.
    """
    n = len(sort_key)
    if n == 0:
        return pd.Series(dtype="int64")
    q, r = divmod(n, 4)
    sizes = [q + (1 if b < r else 0) for b in range(4)]
    scores = np.repeat(np.arange(1, 5), sizes)
    return pd.Series(scores, index=sort_key.index, dtype="int64")


def rfm_scores(users: pd.DataFrame, orders: pd.DataFrame, as_of: str | pd.Timestamp | None = None) -> pd.DataFrame:
    """RFM scores 1-4 (4=best) with deterministic tie-breakers matching SQL.

    R/F/M use NTILE(4) ordered ascending by last paid date / paid orders / paid
    amount; ties are broken by user_id. Total = R+F+M and segments:
      >=10 高价值用户; >=8 潜力成长用户; >=6 稳定活跃用户; else 低活跃待唤醒用户.
    ``as_of`` is the observation date for recency (default: synthetic data end);
    the dashboard passes its selected period end so the metric stays time-aware.
    """
    observation_date = pd.Timestamp(as_of) if as_of is not None else pd.Timestamp("2025-06-30")
    paid = orders.loc[_paid_mask(orders)].copy()
    paid["order_date"] = pd.to_datetime(paid["order_date"])
    # Time-aware scoring: an earlier observation date must not see later orders.
    paid = paid.loc[paid["order_date"] <= observation_date]
    metrics = (
        paid.groupby("user_id", as_index=False)
        .agg(paid_orders=("order_id", "count"), paid_amount=("paid_amount", "sum"), last_paid_date=("order_date", "max"))
    )
    metrics["last_paid_date"] = pd.to_datetime(metrics["last_paid_date"])
    metrics["paid_amount"] = metrics["paid_amount"].round(2)
    r_sorted = metrics.sort_values(["last_paid_date", "user_id"], kind="mergesort")
    f_sorted = metrics.sort_values(["paid_orders", "user_id"], kind="mergesort")
    m_sorted = metrics.sort_values(["paid_amount", "user_id"], kind="mergesort")
    # Re-label the sorted position scores by user_id before mapping them back.
    r_map = _ntile_score(r_sorted["last_paid_date"], True).set_axis(r_sorted["user_id"].to_numpy())
    f_map = _ntile_score(f_sorted["paid_orders"], True).set_axis(f_sorted["user_id"].to_numpy())
    m_map = _ntile_score(m_sorted["paid_amount"], True).set_axis(m_sorted["user_id"].to_numpy())
    metrics["r_score"] = metrics["user_id"].map(r_map)
    metrics["f_score"] = metrics["user_id"].map(f_map)
    metrics["m_score"] = metrics["user_id"].map(m_map)
    metrics["rfm_total"] = metrics["r_score"] + metrics["f_score"] + metrics["m_score"]
    metrics["value_segment"] = np.select(
        [metrics["rfm_total"] >= 10, metrics["rfm_total"] >= 8, metrics["rfm_total"] >= 6],
        ["高价值用户", "潜力成长用户", "稳定活跃用户"],
        default="低活跃待唤醒用户",
    )
    metrics["recency_days"] = (observation_date - metrics["last_paid_date"]).dt.days
    profile = users[["user_id", "city", "age_group", "income_band", "acquisition_channel"]]
    out = metrics.merge(profile, on="user_id", how="left")
    return out.sort_values(["paid_amount", "user_id"], ascending=[False, True]).reset_index(drop=True)


def rfm_segment_summary(scored: pd.DataFrame) -> pd.DataFrame:
    """Aggregate the already-scored user table (no ratio-of-sums mistakes)."""
    grouped = scored.groupby("value_segment", as_index=False).agg(
        users=("user_id", "count"),
        avg_paid_orders=("paid_orders", "mean"),
        avg_paid_amount=("paid_amount", "mean"),
        avg_r_score=("r_score", "mean"),
        avg_f_score=("f_score", "mean"),
        avg_m_score=("m_score", "mean"),
        paid_amount=("paid_amount", "sum"),
    )
    grouped["user_share"] = grouped["users"] / grouped["users"].sum()
    grouped["paid_amount_share"] = grouped["paid_amount"] / grouped["paid_amount"].sum()
    return grouped.sort_values("paid_amount", ascending=False).reset_index(drop=True)
