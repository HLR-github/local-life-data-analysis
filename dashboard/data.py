"""Data access and business calculations for the Streamlit dashboard.

UI code stays in ``app.py`` and chart specs in ``charts.py``.  This module only
transforms DuckDB tables with Pandas, which keeps every displayed number
testable and reproducible.  Dashboard filters change the *observation window*,
not the underlying metric definitions in ``src.metrics.core``.
"""
from __future__ import annotations

from pathlib import Path
from typing import Iterable

import duckdb
import numpy as np
import pandas as pd

from src.metrics.core import cohort_retention, delivery_kpis, order_kpis, repurchase_kpis, rfm_scores, rfm_segment_summary

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB_PATH = ROOT / "data" / "local_life.duckdb"
PAID_STATUSES = ("completed", "refunded")
BASE_TABLES = (
    "users",
    "merchants",
    "products",
    "orders",
    "order_items",
    "delivery",
    "marketing_campaigns",
    "experiments",
    "experiment_assignments",
)


def load_database(db_path: str | Path = DEFAULT_DB_PATH) -> dict[str, pd.DataFrame]:
    """Load the base tables once; derived views stay inside DuckDB/SQL."""
    path = Path(db_path)
    if not path.exists():
        raise FileNotFoundError(
            f"未找到数据库 {path}。请先在项目根目录运行数据处理流水线（见 README）。"
        )
    with duckdb.connect(str(path), read_only=True) as con:
        frames = {name: con.execute(f'SELECT * FROM "{name}"').fetchdf() for name in BASE_TABLES}

    orders = frames["orders"]
    orders["order_date"] = pd.to_datetime(orders["order_date"]).dt.normalize()
    orders["order_time"] = pd.to_datetime(orders["order_time"])
    users = frames["users"]
    users["signup_date"] = pd.to_datetime(users["signup_date"]).dt.normalize()
    campaigns = frames["marketing_campaigns"]
    campaigns["start_time"] = pd.to_datetime(campaigns["start_time"])
    campaigns["end_time"] = pd.to_datetime(campaigns["end_time"])
    experiments = frames["experiments"]
    for col in ("start_time", "end_time"):
        if col in experiments:
            experiments[col] = pd.to_datetime(experiments[col])
    return frames


def date_bounds(orders: pd.DataFrame) -> tuple[pd.Timestamp, pd.Timestamp]:
    """Inclusive available observation bounds (normalized dates)."""
    if orders.empty:
        raise ValueError("orders 表为空，无法确定日期范围")
    return pd.Timestamp(orders["order_date"].min()).normalize(), pd.Timestamp(orders["order_date"].max()).normalize()


def filter_users(
    users: pd.DataFrame,
    *,
    user_cities: Iterable[str] | None = None,
    age_groups: Iterable[str] | None = None,
    income_bands: Iterable[str] | None = None,
) -> pd.DataFrame:
    """Apply optional user-profile selections; ``None``/empty means no restriction."""
    mask = pd.Series(True, index=users.index)
    for col, allowed in (("city", user_cities), ("age_group", age_groups), ("income_band", income_bands)):
        values = list(allowed) if allowed is not None else []
        if values:
            mask &= users[col].isin(values)
    return users.loc[mask].copy()


def select_orders(
    tables: dict[str, pd.DataFrame],
    *,
    start_date: str | pd.Timestamp | None = None,
    end_date: str | pd.Timestamp | None = None,
    merchant_ids: Iterable[str] | None = None,
    merchant_cities: Iterable[str] | None = None,
    categories: Iterable[str] | None = None,
    user_ids: Iterable[str] | None = None,
) -> pd.DataFrame:
    """Filter orders for the dashboard.

    ``user_ids`` is an exact whitelist (an empty list means no users); empty
    lists for merchant/category filters mean "no restriction".  Date bounds
    are inclusive calendar dates.
    """
    orders = tables["orders"]
    mask = pd.Series(True, index=orders.index)
    if start_date is not None:
        mask &= orders["order_date"] >= pd.Timestamp(start_date).normalize()
    if end_date is not None:
        mask &= orders["order_date"] <= pd.Timestamp(end_date).normalize()

    merchant_mask = pd.Series(True, index=tables["merchants"].index)
    has_merchant_filter = False
    merchant_values = list(merchant_ids) if merchant_ids is not None else []
    city_values = list(merchant_cities) if merchant_cities is not None else []
    category_values = list(categories) if categories is not None else []
    if merchant_values:
        merchant_mask &= tables["merchants"]["merchant_id"].isin(merchant_values)
        has_merchant_filter = True
    if city_values:
        merchant_mask &= tables["merchants"]["city"].isin(city_values)
        has_merchant_filter = True
    if category_values:
        merchant_mask &= tables["merchants"]["category"].isin(category_values)
        has_merchant_filter = True
    if has_merchant_filter:
        mask &= orders["merchant_id"].isin(tables["merchants"].loc[merchant_mask, "merchant_id"])
    if user_ids is not None:
        mask &= orders["user_id"].isin(list(user_ids))
    return orders.loc[mask].copy()


def _add_metric_flags(orders: pd.DataFrame) -> pd.DataFrame:
    df = orders.copy()
    paid = df["status"].isin(PAID_STATUSES)
    df["_paid_flag"] = paid.astype("int64")
    df["_cancelled_flag"] = (df["status"] == "cancelled").astype("int64")
    df["_refunded_flag"] = (df["status"] == "refunded").astype("int64")
    df["_paid_gmv"] = df["original_amount"].where(paid, 0.0)
    df["_paid_amount"] = df["paid_amount"].where(paid, 0.0)
    df["_net_paid"] = df["net_paid_amount"].where(paid, 0.0)
    df["_platform_subsidy"] = df["platform_subsidy_amount"].where(paid, 0.0)
    return df


def daily_operations(orders: pd.DataFrame) -> pd.DataFrame:
    """Daily paid GMV / amount, order volume and cancellation rate."""
    cols = ["order_date", "total_orders", "paid_orders", "cancelled_orders", "gmv", "paid_amount", "cancel_rate", "aov"]
    if orders.empty:
        return pd.DataFrame(columns=cols)
    df = _add_metric_flags(orders)
    out = df.groupby("order_date", as_index=False).agg(
        total_orders=("order_id", "count"),
        paid_orders=("_paid_flag", "sum"),
        cancelled_orders=("_cancelled_flag", "sum"),
        gmv=("_paid_gmv", "sum"),
        paid_amount=("_paid_amount", "sum"),
    )
    out["cancel_rate"] = out["cancelled_orders"] / out["total_orders"].replace(0, np.nan)
    out["aov"] = out["paid_amount"] / out["paid_orders"].replace(0, np.nan)
    return out.sort_values("order_date").reset_index(drop=True)


def monthly_operations(orders: pd.DataFrame) -> pd.DataFrame:
    """Monthly paid GMV / amount, order volume and cancellation rate."""
    cols = ["month", "total_orders", "paid_orders", "cancelled_orders", "gmv", "paid_amount", "cancel_rate", "aov"]
    if orders.empty:
        return pd.DataFrame(columns=cols)
    df = _add_metric_flags(orders)
    df["month"] = df["order_date"].dt.to_period("M").dt.to_timestamp()
    out = df.groupby("month", as_index=False).agg(
        total_orders=("order_id", "count"),
        paid_orders=("_paid_flag", "sum"),
        cancelled_orders=("_cancelled_flag", "sum"),
        gmv=("_paid_gmv", "sum"),
        paid_amount=("_paid_amount", "sum"),
    )
    out["cancel_rate"] = out["cancelled_orders"] / out["total_orders"].replace(0, np.nan)
    out["aov"] = out["paid_amount"] / out["paid_orders"].replace(0, np.nan)
    return out.sort_values("month").reset_index(drop=True)


def overview_summary(orders: pd.DataFrame) -> dict[str, float | int]:
    """Platform KPIs on a filtered order set, using the shared core definitions."""
    return order_kpis(orders)


def monthly_user_behavior(
    orders_scope: pd.DataFrame,
    selected_users: pd.DataFrame,
    start_date: pd.Timestamp,
    end_date: pd.Timestamp,
) -> pd.DataFrame:
    """Monthly active buyers, new registrations, paid amount and buyer ARPPU."""
    start = pd.Timestamp(start_date).normalize()
    end = pd.Timestamp(end_date).normalize()
    if start > end:
        return pd.DataFrame(columns=["month", "new_users", "active_buyers", "paid_orders", "paid_amount", "arppu", "paid_orders_per_buyer"])
    months = pd.date_range(start.to_period("M").to_timestamp(), end.to_period("M").to_timestamp(), freq="MS")
    base = pd.DataFrame({"month": months})

    paid = orders_scope.loc[orders_scope["status"].isin(PAID_STATUSES)].copy()
    if not paid.empty:
        paid["month"] = pd.to_datetime(paid["order_date"]).dt.to_period("M").dt.to_timestamp()
        active = paid.groupby("month", as_index=False).agg(
            active_buyers=("user_id", "nunique"),
            paid_orders=("order_id", "count"),
            paid_amount=("paid_amount", "sum"),
        )
    else:
        active = pd.DataFrame(columns=["month", "active_buyers", "paid_orders", "paid_amount"])

    new = selected_users.loc[selected_users["signup_date"].between(start, end)].copy()
    if not new.empty:
        new["month"] = new["signup_date"].dt.to_period("M").dt.to_timestamp()
        new_counts = new.groupby("month", as_index=False).agg(new_users=("user_id", "nunique"))
    else:
        new_counts = pd.DataFrame(columns=["month", "new_users"])

    out = base.merge(active, on="month", how="left").merge(new_counts, on="month", how="left")
    for col in ("active_buyers", "paid_orders", "paid_amount", "new_users"):
        out[col] = out[col].fillna(0)
    out["new_users"] = out["new_users"].astype(int)
    out["active_buyers"] = out["active_buyers"].astype(int)
    out["paid_orders"] = out["paid_orders"].astype(int)
    out["arppu"] = out["paid_amount"] / out["active_buyers"].replace(0, np.nan)
    out["paid_orders_per_buyer"] = out["paid_orders"] / out["active_buyers"].replace(0, np.nan)
    return out


def user_period_kpis(
    orders_scope: pd.DataFrame,
    selected_users: pd.DataFrame,
    start_date: pd.Timestamp,
    end_date: pd.Timestamp,
    retention_full_history: pd.DataFrame,
) -> dict[str, float | int]:
    """New users (registration), active buyers, repeat purchase and weighted M1 retention."""
    start, end = pd.Timestamp(start_date).normalize(), pd.Timestamp(end_date).normalize()
    rep = repurchase_kpis(orders_scope)
    m1 = retention_full_history.loc[retention_full_history["month_index"] == 1]
    m1_n = int(m1["cohort_size"].sum()) if not m1.empty else 0
    return {
        "new_users": int(selected_users["signup_date"].between(start, end).sum()),
        "active_buyers": rep["paying_users"],
        "repurchase_rate": rep["repurchase_rate"],
        "m1_retention": float(m1["retained_users"].sum() / m1_n) if m1_n else np.nan,
        "m1_cohort_users": m1_n,
        "paid_amount_per_buyer": rep["avg_paid_amount_per_buyer"],
        "paid_orders_per_buyer": rep["avg_paid_orders_per_buyer"],
        "repeat_buyer_paid_share": rep["repeat_buyer_paid_share"],
    }


def user_retention_and_rfm(
    selected_users: pd.DataFrame,
    history_orders: pd.DataFrame,
    end_date: pd.Timestamp,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Full-history cohort retention and time-aware RFM for the selected user universe."""
    retention = cohort_retention(history_orders)
    if not retention.empty:
        retention["cohort_label"] = retention["cohort_month"].dt.strftime("%Y-%m")
        retention["month_label"] = "M" + retention["month_index"].astype(str)
        retention["retention_pct"] = retention["retention_rate"] * 100.0
        retention["pct_label"] = retention["retention_pct"].map(lambda value: f"{value:.1f}%")
    else:
        retention = pd.DataFrame(columns=["cohort_month", "month_index", "cohort_size", "retained_users", "retention_rate", "cohort_label", "month_label", "retention_pct", "pct_label"])
    scored = rfm_scores(selected_users, history_orders, as_of=pd.Timestamp(end_date).normalize())
    summary = rfm_segment_summary(scored) if not scored.empty else pd.DataFrame(
        columns=["value_segment", "users", "avg_paid_orders", "avg_paid_amount", "avg_r_score", "avg_f_score", "avg_m_score", "paid_amount", "user_share", "paid_amount_share"]
    )
    if not summary.empty:
        summary["user_share_pct"] = summary["user_share"] * 100.0
        summary["paid_amount_share_pct"] = summary["paid_amount_share"] * 100.0
    return retention, summary


def merchant_performance(orders_scope: pd.DataFrame, merchants: pd.DataFrame) -> pd.DataFrame:
    """Merchant-level order, GMV, paid amount, cancellation and ranking metrics."""
    cols = [
        "merchant_id", "merchant_name", "city", "category", "rating", "total_orders", "paid_orders",
        "cancelled_orders", "refunded_orders", "gmv", "paid_amount", "net_paid_amount", "paying_users",
        "aov", "cancel_rate", "refund_rate", "gmv_rank", "paid_amount_rank", "paid_orders_rank",
    ]
    if orders_scope.empty:
        return pd.DataFrame(columns=cols)
    df = _add_metric_flags(orders_scope)
    totals = df.groupby("merchant_id", as_index=False).agg(
        total_orders=("order_id", "count"),
        paid_orders=("_paid_flag", "sum"),
        cancelled_orders=("_cancelled_flag", "sum"),
        refunded_orders=("_refunded_flag", "sum"),
        gmv=("_paid_gmv", "sum"),
        paid_amount=("_paid_amount", "sum"),
        net_paid_amount=("_net_paid", "sum"),
        paying_users=("user_id", "nunique"),
    )
    # paying_users must count only buyers with paid orders; recalculate with a paid-only subset.
    paid = df.loc[df["_paid_flag"] == 1]
    buyers = paid.groupby("merchant_id", as_index=False).agg(paying_users=("user_id", "nunique"))
    totals = totals.drop(columns=["paying_users"]).merge(buyers, on="merchant_id", how="left")
    totals["paying_users"] = totals["paying_users"].fillna(0).astype(int)
    out = totals.merge(
        merchants[["merchant_id", "merchant_name", "city", "category", "rating"]],
        on="merchant_id", how="left", validate="many_to_one",
    )
    out["aov"] = out["paid_amount"] / out["paid_orders"].replace(0, np.nan)
    out["cancel_rate"] = out["cancelled_orders"] / out["total_orders"].replace(0, np.nan)
    out["refund_rate"] = out["refunded_orders"] / out["paid_orders"].replace(0, np.nan)
    out["gmv_rank"] = out["gmv"].rank(method="min", ascending=False).astype(int)
    out["paid_amount_rank"] = out["paid_amount"].rank(method="min", ascending=False).astype(int)
    out["paid_orders_rank"] = out["paid_orders"].rank(method="min", ascending=False).astype(int)
    return out.sort_values(["paid_amount", "merchant_id"], ascending=[False, True]).reset_index(drop=True)[cols]


TIER_LABELS = {1: "T1 头部领跑", 2: "T2 成长主力", 3: "T3 平稳经营", 4: "T4 尾部待提升"}


def assign_merchant_tiers(performance: pd.DataFrame) -> pd.DataFrame:
    """Quartile tiers (descending paid amount, exact balanced NTILE sizes), matching SQL."""
    out = performance.copy()
    if out.empty:
        out["tier_order"] = pd.Series(dtype="int64")
        out["performance_tier"] = pd.Series(dtype="object")
        return out
    ordered_index = out.sort_values(["paid_amount", "merchant_id"], ascending=[False, True], kind="mergesort").index
    n = len(ordered_index)
    q, r = divmod(n, 4)
    ntiles = np.repeat(np.arange(1, 5), [q + (1 if bucket < r else 0) for bucket in range(4)])
    tier_order = pd.Series(ntiles, index=ordered_index, dtype="int64")
    out["tier_order"] = tier_order
    out["performance_tier"] = out["tier_order"].map(TIER_LABELS)
    return out


def merchant_tier_summary(tiered: pd.DataFrame) -> pd.DataFrame:
    """Summarize already-assigned merchant tiers without averaging ratios incorrectly."""
    cols = ["tier_order", "performance_tier", "merchants", "merchant_share", "total_orders", "paid_orders", "paid_amount", "gmv", "paid_amount_share", "avg_paid_amount_per_merchant", "avg_merchant_aov", "cancel_rate"]
    if tiered.empty:
        return pd.DataFrame(columns=cols)
    out = tiered.groupby(["tier_order", "performance_tier"], as_index=False).agg(
        merchants=("merchant_id", "count"),
        total_orders=("total_orders", "sum"),
        paid_orders=("paid_orders", "sum"),
        cancelled_orders=("cancelled_orders", "sum"),
        paid_amount=("paid_amount", "sum"),
        gmv=("gmv", "sum"),
        avg_paid_amount_per_merchant=("paid_amount", "mean"),
        avg_merchant_aov=("aov", "mean"),
    )
    total_merchants = int(out["merchants"].sum())
    total_paid = float(out["paid_amount"].sum())
    out["merchant_share"] = out["merchants"] / total_merchants if total_merchants else np.nan
    out["paid_amount_share"] = out["paid_amount"] / total_paid if total_paid else np.nan
    out["cancel_rate"] = out["cancelled_orders"] / out["total_orders"].replace(0, np.nan)
    return out.sort_values("tier_order").reset_index(drop=True)[cols]


def prepare_delivery(orders_scope: pd.DataFrame, delivery: pd.DataFrame, merchants: pd.DataFrame) -> pd.DataFrame:
    """Join delivered paid orders to fulfillment and merchant context; one row per order."""
    if delivery.empty or orders_scope.empty:
        return pd.DataFrame(columns=["order_id", "order_date", "order_time", "order_hour", "status", "user_id", "merchant_id", "merchant_name", "city", "category", "delivery_id", "rider_id", "distance_km", "promised_minutes", "actual_minutes", "delay_minutes", "is_late"])
    context = orders_scope[["order_id", "order_date", "order_time", "status", "user_id", "merchant_id"]]
    detail = delivery.merge(context, on="order_id", how="inner", validate="one_to_one")
    detail = detail.merge(merchants[["merchant_id", "merchant_name", "city", "category"]], on="merchant_id", how="left", validate="many_to_one")
    detail["order_date"] = pd.to_datetime(detail["order_date"]).dt.normalize()
    detail["order_time"] = pd.to_datetime(detail["order_time"])
    detail["order_hour"] = detail["order_time"].dt.hour
    detail["actual_minutes"] = detail["actual_minutes"].astype(float)
    detail["promised_minutes"] = detail["promised_minutes"].astype(float)
    detail["delay_minutes"] = detail["actual_minutes"] - detail["promised_minutes"]
    detail["is_late"] = (detail["actual_minutes"] > detail["promised_minutes"]).astype("int64")
    return detail.sort_values(["order_time", "order_id"]).reset_index(drop=True)


def delivery_overview(delivered: pd.DataFrame) -> dict[str, float | int]:
    """Delivery KPIs on paid orders that have a fulfillment record."""
    if delivered.empty:
        return {"deliveries": 0, "late_orders": 0, "late_rate": np.nan, "avg_actual_minutes": np.nan, "avg_promised_minutes": np.nan, "p90_actual_minutes": np.nan}
    return delivery_kpis(delivered)


def hourly_delivery(delivered: pd.DataFrame) -> pd.DataFrame:
    cols = ["order_hour", "deliveries", "late_orders", "late_rate", "late_rate_pct", "avg_actual_minutes", "avg_promised_minutes", "avg_delay_minutes_when_late"]
    if delivered.empty:
        return pd.DataFrame(columns=cols)
    out = delivered.groupby("order_hour", as_index=False).agg(
        deliveries=("order_id", "count"),
        late_orders=("is_late", "sum"),
        avg_actual_minutes=("actual_minutes", "mean"),
        avg_promised_minutes=("promised_minutes", "mean"),
    )
    out["late_rate"] = out["late_orders"] / out["deliveries"]
    out["late_rate_pct"] = out["late_rate"] * 100.0
    late_delay = delivered.loc[delivered["is_late"] == 1].groupby("order_hour")["delay_minutes"].mean()
    out["avg_delay_minutes_when_late"] = out["order_hour"].map(late_delay)
    return out.sort_values("order_hour").reset_index(drop=True)[cols]


def city_delivery(delivered: pd.DataFrame) -> pd.DataFrame:
    cols = ["city", "deliveries", "late_orders", "late_rate", "late_rate_pct", "avg_actual_minutes", "avg_promised_minutes", "avg_delay_minutes_when_late"]
    if delivered.empty:
        return pd.DataFrame(columns=cols)
    out = delivered.groupby("city", as_index=False).agg(
        deliveries=("order_id", "count"),
        late_orders=("is_late", "sum"),
        avg_actual_minutes=("actual_minutes", "mean"),
        avg_promised_minutes=("promised_minutes", "mean"),
    )
    out["late_rate"] = out["late_orders"] / out["deliveries"]
    out["late_rate_pct"] = out["late_rate"] * 100.0
    late_delay = delivered.loc[delivered["is_late"] == 1].groupby("city")["delay_minutes"].mean()
    out["avg_delay_minutes_when_late"] = out["city"].map(late_delay)
    return out.sort_values("late_rate_pct", ascending=False).reset_index(drop=True)[cols]


def merchant_delivery(delivered: pd.DataFrame) -> pd.DataFrame:
    cols = ["merchant_id", "merchant_name", "city", "category", "deliveries", "late_orders", "late_rate", "late_rate_pct", "avg_actual_minutes", "avg_promised_minutes", "avg_delay_minutes_when_late"]
    if delivered.empty:
        return pd.DataFrame(columns=cols)
    out = delivered.groupby(["merchant_id", "merchant_name", "city", "category"], as_index=False).agg(
        deliveries=("order_id", "count"),
        late_orders=("is_late", "sum"),
        avg_actual_minutes=("actual_minutes", "mean"),
        avg_promised_minutes=("promised_minutes", "mean"),
        avg_delay_minutes_when_late=("delay_minutes", "mean"),
    )
    # Mean delay should be conditional on late orders, not diluted by on-time orders.
    late_delay = delivered.loc[delivered["is_late"] == 1].groupby("merchant_id")["delay_minutes"].mean()
    out["avg_delay_minutes_when_late"] = out["merchant_id"].map(late_delay)
    out["late_rate"] = out["late_orders"] / out["deliveries"]
    out["late_rate_pct"] = out["late_rate"] * 100.0
    return out.sort_values("late_rate_pct", ascending=False).reset_index(drop=True)[cols]


def flag_delivery_anomalies(delivered: pd.DataFrame) -> pd.DataFrame:
    """Rule-based follow-up list, matching ``sql/delivery_analysis.sql``.

    Anomaly labels are operational review flags, not proof of fraud or fault.
    """
    if delivered.empty:
        return pd.DataFrame(columns=["order_id", "order_date", "order_hour", "merchant_name", "city", "status", "promised_minutes", "actual_minutes", "delay_minutes", "anomaly_type", "follow_up_priority"])
    df = delivered.copy()
    late = df["actual_minutes"] > df["promised_minutes"]
    very_late = df["actual_minutes"] >= df["promised_minutes"] * 1.5
    refunded = df["status"] == "refunded"
    anomalous = refunded | very_late | (late & (df["delay_minutes"] >= 20))
    df = df.loc[anomalous].copy()
    df["anomaly_type"] = np.select(
        [refunded.loc[df.index] & late.loc[df.index], very_late.loc[df.index], late.loc[df.index] & (df["delay_minutes"] >= 20)],
        ["退款且超时", "严重超时", "明显超时"],
        default="已退款",
    )
    df["follow_up_priority"] = np.where(refunded.loc[df.index] | very_late.loc[df.index], "高", np.where(df["delay_minutes"] >= 20, "中", "低"))
    priority_order = {"高": 0, "中": 1, "低": 2}
    df["_priority_order"] = df["follow_up_priority"].map(priority_order)
    df = df.sort_values(["_priority_order", "delay_minutes", "order_id"], ascending=[True, False, True], kind="mergesort")
    cols = ["order_id", "order_date", "order_hour", "merchant_name", "city", "status", "promised_minutes", "actual_minutes", "delay_minutes", "anomaly_type", "follow_up_priority"]
    return df[cols].reset_index(drop=True)


def campaign_summary_scoped(
    orders_scope: pd.DataFrame,
    campaigns: pd.DataFrame,
    campaign_ids: Iterable[str] | None = None,
) -> pd.DataFrame:
    """Campaign funnel / subsidy / efficiency in the current order scope."""
    camps = campaigns.copy()
    selected_campaign_ids = list(campaign_ids) if campaign_ids is not None else []
    if selected_campaign_ids:
        camps = camps.loc[camps["campaign_id"].isin(selected_campaign_ids)].copy()
    if camps.empty:
        return pd.DataFrame(columns=["campaign_id", "campaign_name", "campaign_type", "start_time", "end_time", "budget_amount", "participating_users", "total_orders", "paid_orders", "cancelled_orders", "gmv", "paid_amount", "net_paid_amount", "total_discount", "platform_subsidy", "aov", "paid_amount_per_participant", "discount_rate", "budget_utilization", "gmv_per_subsidy_yuan"])
    df = _add_metric_flags(orders_scope)
    df = df.loc[df["campaign_id"].notna() & df["campaign_id"].isin(camps["campaign_id"])].copy()
    # Participation follows SQL: distinct users across campaign-tagged orders in scope.
    if not df.empty:
        metrics = df.groupby("campaign_id", as_index=False).agg(
            participating_users=("user_id", "nunique"),
            total_orders=("order_id", "count"),
            paid_orders=("_paid_flag", "sum"),
            cancelled_orders=("_cancelled_flag", "sum"),
            gmv=("_paid_gmv", "sum"),
            paid_amount=("_paid_amount", "sum"),
            net_paid_amount=("_net_paid", "sum"),
            platform_subsidy=("_platform_subsidy", "sum"),
        )
        paid = df.loc[df["_paid_flag"] == 1].copy()
        if not paid.empty:
            paid["_discount"] = paid["discount_amount"]
            disc = paid.groupby("campaign_id", as_index=False).agg(total_discount=("_discount", "sum"))
            metrics = metrics.merge(disc, on="campaign_id", how="left")
        else:
            metrics["total_discount"] = 0.0
    else:
        metrics = pd.DataFrame(columns=["campaign_id", "participating_users", "total_orders", "paid_orders", "cancelled_orders", "gmv", "paid_amount", "net_paid_amount", "platform_subsidy", "total_discount"])
    out = camps.merge(metrics, on="campaign_id", how="left")
    fill_zero = ["participating_users", "total_orders", "paid_orders", "cancelled_orders", "gmv", "paid_amount", "net_paid_amount", "platform_subsidy", "total_discount"]
    out[fill_zero] = out[fill_zero].fillna(0)
    for col in ("participating_users", "total_orders", "paid_orders", "cancelled_orders"):
        out[col] = out[col].astype(int)
    out["aov"] = out["paid_amount"] / out["paid_orders"].replace(0, np.nan)
    out["paid_amount_per_participant"] = out["paid_amount"] / out["participating_users"].replace(0, np.nan)
    out["discount_rate"] = out["total_discount"] / out["gmv"].replace(0, np.nan)
    out["budget_utilization"] = out["platform_subsidy"] / out["budget_amount"].replace(0, np.nan)
    out["gmv_per_subsidy_yuan"] = out["gmv"] / out["platform_subsidy"].replace(0, np.nan)
    return out.sort_values("start_time").reset_index(drop=True)


def campaign_period_kpis(orders_scope: pd.DataFrame, summary: pd.DataFrame) -> dict[str, float | int]:
    """Distinct-user campaign KPIs over the selected campaigns and order scope."""
    if summary.empty:
        return {"participating_users": 0, "total_orders": 0, "paid_orders": 0, "paid_amount": 0.0, "gmv": 0.0, "platform_subsidy": 0.0, "gmv_per_subsidy": np.nan}
    df = _add_metric_flags(orders_scope)
    df = df.loc[df["campaign_id"].notna() & df["campaign_id"].isin(summary["campaign_id"])].copy()
    paid = df.loc[df["_paid_flag"] == 1]
    gmv = float(paid["_paid_gmv"].sum())
    subsidy = float(paid["_platform_subsidy"].sum())
    return {
        "participating_users": int(df["user_id"].nunique()),
        "total_orders": int(len(df)),
        "paid_orders": int(len(paid)),
        "paid_amount": float(paid["_paid_amount"].sum()),
        "gmv": gmv,
        "platform_subsidy": subsidy,
        "gmv_per_subsidy": gmv / subsidy if subsidy > 0 else np.nan,
    }
