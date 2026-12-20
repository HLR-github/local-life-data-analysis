"""SQL vs Pandas cross-validation for key business and experiment metrics."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from src.analysis.ab_test import analyze_experiment
from src.config import PROCESSED_DIR, SQL_RESULTS_DIR, TABLES_DIR
from src.metrics.core import cohort_retention, delivery_kpis, order_kpis, repurchase_kpis, rfm_scores, rfm_segment_summary


def load_processed(data_dir=PROCESSED_DIR) -> dict[str, pd.DataFrame]:
    base = Path(data_dir)
    return {name: pd.read_csv(base / f"{name}.csv") for name in ["orders", "delivery", "users", "experiment_assignments", "merchants"]}


def _tol(metric: str) -> float:
    if metric.endswith("_rate") or metric.endswith("_share") or metric == "paid_to_net_paid_ratio" or metric == "contribution_margin":
        return 0.00011
    if metric in {"avg_paid_orders_per_invited_user", "avg_paid_orders_per_converted_user"}:
        return 0.0011
    if metric in {"invited_users", "converted_users", "paid_orders", "deliveries", "late_orders", "paying_users", "repeat_buyers", "total_orders", "completed_orders", "refunded_orders", "cancelled_orders", "active_merchants", "users"}:
        return 0.0
    return 0.011


def _row(domain: str, metric: str, py: Any, sql: Any, tol: float, rows_compared: int = 1) -> dict[str, Any]:
    diff = abs(float(py) - float(sql))
    return {"domain": domain, "metric": metric, "python_value": float(py), "sql_value": float(sql), "abs_diff": diff, "tolerance": tol, "rows_compared": rows_compared, "passed": bool(diff <= tol + 1e-12)}


def cross_validate(data: dict[str, pd.DataFrame] | None = None, sql_dir=SQL_RESULTS_DIR) -> pd.DataFrame:
    """Compare fresh Pandas calculations against saved DuckDB SQL query results."""
    data = data or load_processed()
    sql_dir = Path(sql_dir)
    orders, delivery, users = data["orders"], data["delivery"], data["users"]
    rows: list[dict[str, Any]] = []

    sql_public = pd.read_csv(sql_dir / "platform_kpi.csv").iloc[0]
    for metric, value in order_kpis(orders).items():
        if metric in sql_public.index:
            rows.append(_row("platform_kpi", metric, value, sql_public[metric], _tol(metric)))

    sql_delivery = pd.read_csv(sql_dir / "delivery_kpis.csv").iloc[0]
    for metric, value in delivery_kpis(delivery).items():
        if metric in sql_delivery.index:
            rows.append(_row("delivery_kpis", metric, value, sql_delivery[metric], _tol(metric)))

    sql_repeat = pd.read_csv(sql_dir / "repurchase_summary.csv").iloc[0]
    for metric, value in repurchase_kpis(orders).items():
        if metric in sql_repeat.index:
            rows.append(_row("repurchase_summary", metric, value, sql_repeat[metric], _tol(metric)))

    # Monthly first-paid-order cohort retention: compare row keys and every value.
    py_cohort = cohort_retention(orders)
    sql_cohort = pd.read_csv(sql_dir / "cohort_retention.csv")
    for df in (py_cohort, sql_cohort):
        df["cohort_month"] = pd.to_datetime(df["cohort_month"])
    key = ["cohort_month", "month_index"]
    merged = py_cohort.merge(sql_cohort, on=key, how="outer", suffixes=("_py", "_sql"), indicator=True)
    rows.append({"domain": "cohort_retention", "metric": "matching_cohort_month_cells", "python_value": float((merged["_merge"] == "both").sum()), "sql_value": float(len(sql_cohort)), "abs_diff": float((merged["_merge"] != "both").sum()), "tolerance": 0.0, "rows_compared": len(merged), "passed": bool((merged["_merge"] == "both").all())})
    for metric, tol in [("cohort_size", 0.0), ("retained_users", 0.0), ("retention_rate", 0.00011)]:
        diff = (merged[f"{metric}_py"] - merged[f"{metric}_sql"]).abs().max()
        rows.append({"domain": "cohort_retention", "metric": f"{metric}_max_abs_diff", "python_value": float(diff), "sql_value": 0.0, "abs_diff": float(diff), "tolerance": tol, "rows_compared": len(merged), "passed": bool(diff <= tol)})

    # User-level RFM: exact score and segment agreement after explicit NTILE tie-breaking.
    py_rfm = rfm_scores(users, orders)
    sql_rfm = pd.read_csv(sql_dir / "rfm_scores.csv")
    rfm = py_rfm.merge(sql_rfm, on="user_id", how="outer", suffixes=("_py", "_sql"), indicator=True)
    rows.append({"domain": "rfm_scores", "metric": "matching_users", "python_value": float((rfm["_merge"] == "both").sum()), "sql_value": float(len(sql_rfm)), "abs_diff": float((rfm["_merge"] != "both").sum()), "tolerance": 0.0, "rows_compared": len(rfm), "passed": bool((rfm["_merge"] == "both").all())})
    for metric in ["r_score", "f_score", "m_score", "rfm_total"]:
        mismatches = int((rfm[f"{metric}_py"] != rfm[f"{metric}_sql"]).sum())
        rows.append({"domain": "rfm_scores", "metric": f"{metric}_mismatched_users", "python_value": float(mismatches), "sql_value": 0.0, "abs_diff": float(mismatches), "tolerance": 0.0, "rows_compared": len(rfm), "passed": mismatches == 0})
    seg_mismatches = int((rfm["value_segment_py"] != rfm["value_segment_sql"]).sum())
    rows.append({"domain": "rfm_scores", "metric": "value_segment_mismatched_users", "python_value": float(seg_mismatches), "sql_value": 0.0, "abs_diff": float(seg_mismatches), "tolerance": 0.0, "rows_compared": len(rfm), "passed": seg_mismatches == 0})
    rows.append(_row("rfm_scores", "paid_orders_total", rfm["paid_orders_py"].sum(), rfm["paid_orders_sql"].sum(), 0.0))

    py_seg = rfm_segment_summary(py_rfm)
    sql_seg = pd.read_csv(sql_dir / "rfm_segment_summary.csv")
    seg = py_seg.merge(sql_seg, on="value_segment", how="outer", suffixes=("_py", "_sql"), indicator=True)
    rows.append({"domain": "rfm_segment_summary", "metric": "matching_segments", "python_value": float((seg["_merge"] == "both").sum()), "sql_value": float(len(sql_seg)), "abs_diff": float((seg["_merge"] != "both").sum()), "tolerance": 0.0, "rows_compared": len(seg), "passed": bool((seg["_merge"] == "both").all())})
    for metric, tol in [("users", 0.0), ("paid_amount", 0.011), ("user_share", 0.00011), ("paid_amount_share", 0.00011)]:
        diff = (seg[f"{metric}_py"] - seg[f"{metric}_sql"]).abs().max()
        rows.append({"domain": "rfm_segment_summary", "metric": f"{metric}_max_abs_diff", "python_value": float(diff), "sql_value": 0.0, "abs_diff": float(diff), "tolerance": tol, "rows_compared": len(seg), "passed": bool(diff <= tol)})

    # Experiment ITT aggregates and contribution-profit reconstruction.
    result = analyze_experiment()
    py_exp = result["overview"].copy()
    py_exp["paid_to_net_paid_ratio"] = py_exp["paid_amount"] / py_exp["net_paid_amount"]
    py_exp = py_exp.rename(columns={"paid_per_invited_user": "arpu_paid_amount"})
    sql_exp = pd.read_csv(sql_dir / "experiment_overview.csv")
    exp = py_exp.merge(sql_exp, on="group_name", how="outer", suffixes=("_py", "_sql"), indicator=True)
    rows.append({"domain": "experiment_overview", "metric": "matching_groups", "python_value": float((exp["_merge"] == "both").sum()), "sql_value": float(len(sql_exp)), "abs_diff": float((exp["_merge"] != "both").sum()), "tolerance": 0.0, "rows_compared": len(exp), "passed": bool((exp["_merge"] == "both").all())})
    for metric in sorted(set(sql_exp.columns) - {"group_name"}):
        py_col, sql_col = f"{metric}_py", f"{metric}_sql"
        if py_col not in exp.columns or sql_col not in exp.columns:
            continue
        diff = (exp[py_col] - exp[sql_col]).abs().max()
        tol = _tol(metric)
        rows.append({"domain": "experiment_overview", "metric": f"{metric}_max_abs_diff", "python_value": float(diff), "sql_value": 0.0, "abs_diff": float(diff), "tolerance": tol, "rows_compared": len(exp), "passed": bool(diff <= tol + 1e-12)})

    return pd.DataFrame(rows)


def run_cross_validation(output_dir=TABLES_DIR) -> pd.DataFrame:
    result = cross_validate()
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    result.to_csv(output_dir / "cross_validation.csv", index=False, encoding="utf-8-sig")
    return result


if __name__ == "__main__":
    table = run_cross_validation()
    print(f"Cross-validation checks: {len(table)}, passed: {int(table['passed'].sum())}")
    if not table["passed"].all():
        print(table.loc[~table["passed"]].to_string(index=False))
        raise SystemExit(1)
