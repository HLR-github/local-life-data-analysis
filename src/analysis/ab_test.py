"""Randomized coupon experiment: user-level metrics, hypothesis tests, power.

All inputs are synthetic. Treatment was assigned 1:1 within city (stratum);
this module analyzes the ITT (intention-to-treat) effect on all invited users:
every assigned user stays in the assigned arm regardless of whether they order.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats

from src.config import (
    AS_OF_DATE,
    ASSIGNMENT_DATE,
    ELIGIBILITY_LOOKBACK_START,
    EXPERIMENT,
    EXPERIMENT_DISCOUNT_RATE,
    EXPERIMENT_END,
    EXPERIMENT_ID,
    EXPERIMENT_MAX_DISCOUNT,
    EXPERIMENT_MIN_SPEND,
    EXPERIMENT_PAYMENT_FEE_RATE,
    EXPERIMENT_START,
    EXPERIMENT_UNIT_SERVICE_COST,
    PROCESSED_DIR,
)

PAID_STATUSES = ("completed", "refunded")
ALPHA = 0.05
POWER = 0.80


def load_inputs(data_dir=PROCESSED_DIR) -> dict[str, pd.DataFrame]:
    base = Path(data_dir)
    assignments = pd.read_csv(base / "experiment_assignments.csv")
    orders = pd.read_csv(base / "orders.csv")
    merchants = pd.read_csv(base / "merchants.csv")
    users = pd.read_csv(base / "users.csv")
    return {"assignments": assignments, "orders": orders, "merchants": merchants, "users": users}


def build_user_level(inputs: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """One row per invited user with pre-period and experiment-window metrics."""
    assignments = inputs["assignments"]
    assignments = assignments.loc[assignments["experiment_id"] == EXPERIMENT_ID, ["user_id", "group", "stratum"]].copy()
    assignments = assignments.rename(columns={"group": "group_name"})
    orders = inputs["orders"]
    orders = orders.loc[orders["status"].isin(PAID_STATUSES)].copy()
    orders["order_date"] = pd.to_datetime(orders["order_date"])
    merchants = inputs["merchants"][["merchant_id", "commission_rate"]]
    orders = orders.merge(merchants, on="merchant_id", how="left", validate="many_to_one")
    orders["commission_revenue"] = orders["net_paid_amount"] * orders["commission_rate"]

    pre_start, pre_end = pd.Timestamp(ELIGIBILITY_LOOKBACK_START), pd.Timestamp(ASSIGNMENT_DATE) - pd.Timedelta(days=1)
    start, end = pd.Timestamp(EXPERIMENT_START), pd.Timestamp(EXPERIMENT_END)
    pre = orders.loc[orders["order_date"].between(pre_start, pre_end)].groupby("user_id", as_index=False).agg(
        pre_paid_orders=("order_id", "count"), pre_paid_amount=("paid_amount", "sum")
    )
    exp = orders.loc[orders["order_date"].between(start, end)].groupby("user_id", as_index=False).agg(
        paid_orders=("order_id", "count"),
        gmv=("original_amount", "sum"),
        paid_amount=("paid_amount", "sum"),
        net_paid_amount=("net_paid_amount", "sum"),
        experiment_subsidy=("experiment_subsidy_amount", "sum"),
        platform_subsidy=("platform_subsidy_amount", "sum"),
        commission_revenue=("commission_revenue", "sum"),
    )
    user = assignments.merge(pre, on="user_id", how="left").merge(exp, on="user_id", how="left")
    sum_cols = ["pre_paid_orders", "pre_paid_amount", "paid_orders", "gmv", "paid_amount", "net_paid_amount", "experiment_subsidy", "platform_subsidy", "commission_revenue"]
    user[sum_cols] = user[sum_cols].fillna(0.0)
    user["converted"] = (user["paid_orders"] > 0).astype(int)
    user["variable_service_cost"] = user["paid_orders"] * EXPERIMENT_UNIT_SERVICE_COST
    user["payment_fee"] = user["paid_amount"] * EXPERIMENT_PAYMENT_FEE_RATE
    user["contribution_profit"] = (
        user["commission_revenue"]
        - user["platform_subsidy"]
        - user["experiment_subsidy"]
        - user["variable_service_cost"]
        - user["payment_fee"]
    )
    signup = inputs["users"][["user_id", "signup_date", "city"]].copy()
    signup["signup_date"] = pd.to_datetime(signup["signup_date"])
    user = user.merge(signup, on="user_id", how="left", validate="one_to_one")
    user["tenure_days_at_assignment"] = (pd.Timestamp(ASSIGNMENT_DATE) - user["signup_date"]).dt.days
    return user


def summarize_groups(user: pd.DataFrame) -> pd.DataFrame:
    out = user.groupby("group_name", as_index=True).agg(
        invited_users=("user_id", "nunique"),
        converted_users=("converted", "sum"),
        paid_orders=("paid_orders", "sum"),
        gmv=("gmv", "sum"),
        paid_amount=("paid_amount", "sum"),
        net_paid_amount=("net_paid_amount", "sum"),
        experiment_subsidy=("experiment_subsidy", "sum"),
        platform_subsidy=("platform_subsidy", "sum"),
        commission_revenue=("commission_revenue", "sum"),
        variable_service_cost=("variable_service_cost", "sum"),
        payment_fee=("payment_fee", "sum"),
        contribution_profit=("contribution_profit", "sum"),
    ).reset_index()
    out["conversion_rate"] = out["converted_users"] / out["invited_users"]
    out["aov"] = out["paid_amount"] / out["paid_orders"]
    out["paid_per_invited_user"] = out["paid_amount"] / out["invited_users"]
    out["paid_orders_per_invited_user"] = out["paid_orders"] / out["invited_users"]
    out["avg_paid_orders_per_converted_user"] = out["paid_orders"] / out["converted_users"]
    out["avg_paid_amount_per_converted_user"] = out["paid_amount"] / out["converted_users"]
    out["profit_per_invited_user"] = out["contribution_profit"] / out["invited_users"]
    out["subsidy_per_invited_user"] = out["experiment_subsidy"] / out["invited_users"]
    out["subsidy_per_converted_user"] = out["experiment_subsidy"] / out["converted_users"]
    out["contribution_margin"] = out["contribution_profit"] / out["net_paid_amount"]
    return out.sort_values("group_name").reset_index(drop=True)


def two_proportion_test(x_t: int, n_t: int, x_c: int, n_c: int, alpha: float = ALPHA) -> dict[str, Any]:
    """Two-sided pooled z-test for H0: p_t = p_c; Wald CI uses unpooled SE."""
    p_t, p_c = x_t / n_t, x_c / n_c
    diff = p_t - p_c
    p_pool = (x_t + x_c) / (n_t + n_c)
    se_pooled = np.sqrt(p_pool * (1 - p_pool) * (1 / n_t + 1 / n_c))
    z = diff / se_pooled if se_pooled > 0 else np.nan
    p_value = float(2 * stats.norm.sf(abs(z))) if np.isfinite(z) else np.nan
    se_unpooled = np.sqrt(p_t * (1 - p_t) / n_t + p_c * (1 - p_c) / n_c)
    z_crit = stats.norm.ppf(1 - alpha / 2)
    return {
        "treatment_rate": p_t,
        "control_rate": p_c,
        "absolute_diff": diff,
        "relative_lift": diff / p_c if p_c else np.nan,
        "ci_low": diff - z_crit * se_unpooled,
        "ci_high": diff + z_crit * se_unpooled,
        "statistic": z,
        "p_value": p_value,
        "standard_error": se_unpooled,
        "method": "双比例 z 检验（H0 合并方差；CI 用非合并方差）",
    }


def welch_test(treatment: np.ndarray | pd.Series, control: np.ndarray | pd.Series, alpha: float = ALPHA) -> dict[str, Any]:
    """Welch's t-test on user-level values (unequal variances, two-sided)."""
    t = pd.Series(treatment, dtype=float).dropna().to_numpy()
    c = pd.Series(control, dtype=float).dropna().to_numpy()
    n_t, n_c = len(t), len(c)
    m_t, m_c = t.mean(), c.mean()
    v_t, v_c = t.var(ddof=1), c.var(ddof=1)
    diff = m_t - m_c
    se = np.sqrt(v_t / n_t + v_c / n_c)
    if se == 0:
        return {"treatment_mean": m_t, "control_mean": m_c, "absolute_diff": diff, "relative_lift": np.nan, "ci_low": np.nan, "ci_high": np.nan, "statistic": np.nan, "p_value": np.nan, "method": "Welch t 检验（两组方差均为0）"}
    df = (v_t / n_t + v_c / n_c) ** 2 / ((v_t / n_t) ** 2 / (n_t - 1) + (v_c / n_c) ** 2 / (n_c - 1))
    t_stat = diff / se
    p_value = float(2 * stats.t.sf(abs(t_stat), df))
    critical = stats.t.ppf(1 - alpha / 2, df)
    return {
        "treatment_mean": m_t,
        "control_mean": m_c,
        "absolute_diff": diff,
        "relative_lift": diff / m_c if m_c != 0 else np.nan,
        "ci_low": diff - critical * se,
        "ci_high": diff + critical * se,
        "statistic": t_stat,
        "p_value": p_value,
        "degrees_of_freedom": float(df),
        "method": "Welch t 检验（双侧，用户级观测）",
    }


def ratio_diff_test(numerator_t: pd.Series, denominator_t: pd.Series, numerator_c: pd.Series, denominator_c: pd.Series, alpha: float = ALPHA) -> dict[str, Any]:
    """Order-level ratio metric (e.g. AOV) with user-clustered delta-method CI.

    Each user is an independent observation; the group metric is
    ``sum(numerator) / sum(denominator)``. The delta-method variance accounts
    for users contributing multiple orders, so the CI is not falsely narrow.
    """
    def ratio_and_var(num: pd.Series, den: pd.Series) -> tuple[float, float]:
        num = num.astype(float)
        den = den.astype(float)
        n = len(num)
        ratio = num.sum() / den.sum()
        residual = num - ratio * den
        var = n / (n - 1) * float((residual**2).sum()) / float(den.sum() ** 2)
        return float(ratio), var

    r_t, v_t = ratio_and_var(numerator_t, denominator_t)
    r_c, v_c = ratio_and_var(numerator_c, denominator_c)
    diff = r_t - r_c
    se = float(np.sqrt(v_t + v_c))
    z = diff / se if se > 0 else np.nan
    z_crit = stats.norm.ppf(1 - alpha / 2)
    return {
        "treatment_mean": r_t,
        "control_mean": r_c,
        "absolute_diff": diff,
        "relative_lift": diff / r_c if r_c else np.nan,
        "ci_low": diff - z_crit * se,
        "ci_high": diff + z_crit * se,
        "statistic": z,
        "p_value": float(2 * stats.norm.sf(abs(z))) if np.isfinite(z) else np.nan,
        "method": "用户聚类 delta 方法 z 检验（订单级比率指标）",
    }


def _continuous_row(name: str, label: str, unit: str, treatment: pd.Series, control: pd.Series) -> dict[str, Any]:
    r = welch_test(treatment, control)
    r.update({"metric": name, "metric_label": label, "unit": unit, "kind": "continuous"})
    return r


def analyze_experiment(inputs: dict[str, pd.DataFrame] | None = None) -> dict[str, Any]:
    """Run the pre-specified ITT analysis and secondary user-level tests."""
    inputs = inputs or load_inputs()
    user = build_user_level(inputs)
    overview = summarize_groups(user)
    t_rows = user.loc[user["group_name"] == "treatment"]
    c_rows = user.loc[user["group_name"] == "control"]
    rows: list[dict[str, Any]] = []

    conv = two_proportion_test(int(t_rows["converted"].sum()), len(t_rows), int(c_rows["converted"].sum()), len(c_rows))
    conv.update({"metric": "conversion_rate", "metric_label": "支付转化率（组内至少1单的受邀用户占比）", "unit": "%", "kind": "binary", "treatment_mean": conv["treatment_rate"], "control_mean": conv["control_rate"]})
    rows.append(conv)

    for col, name, label, unit in [
        ("paid_amount", "paid_amount_per_invited_user", "受邀用户人均实付（含未下单用户）", "元/人"),
        ("gmv", "gmv_per_invited_user", "受邀用户人均 GMV（含未下单用户）", "元/人"),
        ("paid_orders", "paid_orders_per_invited_user", "受邀用户人均支付订单（含未下单用户）", "单/人"),
        ("contribution_profit", "contribution_profit_per_invited_user", "受邀用户人均贡献利润（含未下单用户）", "元/人"),
    ]:
        rows.append(_continuous_row(name, label, unit, t_rows[col], c_rows[col]))

    aov = ratio_diff_test(t_rows["paid_amount"], t_rows["paid_orders"], c_rows["paid_amount"], c_rows["paid_orders"])
    aov.update({"metric": "order_level_aov", "metric_label": "订单级客单价（实付金额 / 支付订单量）", "unit": "元/单", "kind": "ratio"})
    rows.append(aov)

    # Conditional (per converted user) metrics are secondary/exploratory: conversion is affected by treatment,
    # so this selection is a post-treatment subgroup and must not replace the ITT result.
    t_conv, c_conv = t_rows.loc[t_rows["converted"] == 1], c_rows.loc[c_rows["converted"] == 1]
    for col, name, label, unit in [
        ("paid_amount", "avg_paid_amount_per_converted_user", "转化用户人均实付（非订单级客单价）", "元/转化用户"),
        ("paid_orders", "paid_orders_per_converted_user", "转化用户人均支付订单", "单/转化用户"),
        ("contribution_profit", "contribution_profit_per_converted_user", "转化用户人均贡献利润", "元/转化用户"),
    ]:
        rows.append(_continuous_row(name, label, unit, t_conv[col], c_conv[col]))

    tests = pd.DataFrame(rows)
    tests["significant_5pct"] = tests["p_value"] < ALPHA
    tests["significant_after_holm"] = False
    # Holm correction over all 9 reported hypothesis tests.
    order = tests["p_value"].sort_values().index.tolist()
    m = len(order)
    running = 0.0
    for rank, idx in enumerate(order):
        adj = min(1.0, max(running, (m - rank) * tests.loc[idx, "p_value"]))
        tests.loc[idx, "p_value_holm"] = adj
        running = adj
        tests.loc[idx, "significant_after_holm"] = adj < ALPHA

    # Randomization checks.
    counts = user.groupby("group_name").size()
    chi2, p_srm = stats.chisquare(counts.to_numpy(), f_exp=np.repeat(counts.sum() / len(counts), len(counts)))
    srm = {"chi2": float(chi2), "p_value": float(p_srm), "counts": counts.to_dict(), "note": "1:1 随机分组比例卡方检验；p>=0.05 未发现样本比例失衡"}
    balance_rows = []
    for col, label in [
        ("pre_paid_orders", "实验前60天支付订单数"),
        ("pre_paid_amount", "实验前60天实付金额"),
        ("tenure_days_at_assignment", "注册至分组日天数"),
    ]:
        t, c = t_rows[col].astype(float), c_rows[col].astype(float)
        pooled_sd = np.sqrt((t.var(ddof=1) + c.var(ddof=1)) / 2)
        smd = (t.mean() - c.mean()) / pooled_sd if pooled_sd > 0 else np.nan
        balance_rows.append({"covariate": col, "label": label, "treatment_mean": t.mean(), "control_mean": c.mean(), "standardized_mean_diff": smd, "welch_p_value": welch_test(t, c)["p_value"]})
    balance = pd.DataFrame(balance_rows)

    n_per_arm = int(np.floor(user["user_id"].nunique() / 2))
    p_base = float(overview.loc[overview["group_name"] == "control", "conversion_rate"].iloc[0])
    z_alpha = stats.norm.ppf(1 - ALPHA / 2)
    z_power = stats.norm.ppf(POWER)
    mde = (z_alpha + z_power) * np.sqrt(2 * p_base * (1 - p_base) / n_per_arm)
    mde_pp = float(mde * 100)
    # Approximate sample size per arm for a 3 pp absolute MDE using the same normal approximation.
    p_alt = p_base + 0.03
    p_bar = (p_base + p_alt) / 2
    n_for_3pp = ((z_alpha * np.sqrt(2 * p_bar * (1 - p_bar)) + z_power * np.sqrt(p_base * (1 - p_base) + p_alt * (1 - p_alt))) / 0.03) ** 2
    power_info = {
        "alpha": ALPHA,
        "target_power": POWER,
        "control_conversion": p_base,
        "n_per_arm": n_per_arm,
        "approx_mde_at_80pct_power": float(mde),
        "approx_mde_percentage_points": mde_pp,
        "approx_required_n_per_arm_for_3pp_mde": float(np.ceil(n_for_3pp)),
        "note": "基于控制组转化率、双侧 alpha=0.05、power=80% 的正态近似；未做多重比较设计功效校正。",
    }
    return {"user_level": user, "overview": overview, "tests": tests, "srm": srm, "balance": balance, "power": power_info}


def format_rate(value: float, digits: int = 2) -> str:
    return f"{value * 100:.{digits}f}%"


__all__ = [
    "ALPHA",
    "EXPERIMENT",
    "EXPERIMENT_DISCOUNT_RATE",
    "EXPERIMENT_MAX_DISCOUNT",
    "EXPERIMENT_MIN_SPEND",
    "POWER",
    "analyze_experiment",
    "build_user_level",
    "format_rate",
    "load_inputs",
    "summarize_groups",
    "two_proportion_test",
    "welch_test",
]
