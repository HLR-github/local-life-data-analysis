"""Validate, clean and normalise the synthetic raw tables.

Usage:
    python scripts/clean_data.py

Outputs
-------
data/processed/<table>.csv       typed, trimmed copies consumed by build_database.py
data/processed/data_quality.csv  one row per automated check (PASS / FAIL)
data/processed/data_quality.json machine-readable summary

The raw generator already produces a structurally clean dataset. This stage
does NOT delete inconvenient orders. It makes null conventions explicit,
validates referential integrity/business rules and records every check.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.config import (  # noqa: E402
    CITIES, END_DATE, EXPERIMENT_END, EXPERIMENT_ID, EXPERIMENT_START, PAID_STATUSES,
    PROCESSED_DIR, RAW_DIR, START_DATE,
)

TABLES = [
    "users", "merchants", "products", "orders", "order_items", "delivery",
    "marketing_campaigns", "experiments", "experiment_assignments",
]
STRING_COLUMNS = {
    "users": ["user_id", "signup_date", "city", "age_group", "income_band", "acquisition_channel"],
    "merchants": ["merchant_id", "merchant_name", "category", "city", "district", "joined_date"],
    "products": ["product_id", "merchant_id", "product_name", "category"],
    "orders": [
        "order_id", "user_id", "merchant_id", "order_time", "order_date", "status",
        "cancellation_reason", "campaign_id",
    ],
    "order_items": ["order_item_id", "order_id", "product_id"],
    "delivery": ["delivery_id", "order_id", "rider_id"],
    "marketing_campaigns": [
        "campaign_id", "campaign_name", "campaign_type", "target_segment", "start_time", "end_time",
        "discount_type", "channel",
    ],
    "experiments": [
        "experiment_id", "experiment_name", "start_time", "end_time", "assignment_unit", "treatment_rule",
        "control_rule", "primary_metric", "eligibility_rule", "notes",
    ],
    "experiment_assignments": ["experiment_id", "user_id", "group", "assigned_at", "stratum"],
}
REQUIRED_COLUMNS = {
    "users": ["user_id", "signup_date", "city", "age_group", "income_band", "acquisition_channel"],
    "merchants": ["merchant_id", "merchant_name", "category", "city", "district", "rating", "commission_rate", "joined_date"],
    "products": ["product_id", "merchant_id", "product_name", "category", "unit_price"],
    "orders": [
        "order_id", "user_id", "merchant_id", "order_time", "order_date", "status", "cancellation_reason",
        "campaign_id", "original_amount", "merchant_discount_amount", "platform_subsidy_amount",
        "experiment_subsidy_amount", "discount_amount", "payable_amount", "paid_amount", "refund_amount",
        "net_paid_amount",
    ],
    "order_items": ["order_item_id", "order_id", "product_id", "quantity", "unit_price", "line_amount"],
    "delivery": ["delivery_id", "order_id", "rider_id", "distance_km", "promised_minutes", "actual_minutes"],
    "marketing_campaigns": [
        "campaign_id", "campaign_name", "campaign_type", "target_segment", "start_time", "end_time",
        "discount_type", "discount_value", "min_spend", "max_discount", "budget_amount", "channel",
    ],
    "experiments": STRING_COLUMNS["experiments"],
    "experiment_assignments": STRING_COLUMNS["experiment_assignments"],
}
CATEGORIES = ["fast_food", "casual_dining", "drinks_dessert", "snacks_late_night", "bakery", "fresh_fruit"]
CANCEL_REASONS = ["user_change_mind", "delivery_too_slow", "merchant_sold_out", "payment_timeout", "other"]


def load_dataset(directory: Path) -> dict[str, pd.DataFrame]:
    """Read all tables with explicit string dtypes for identifier columns."""
    tables: dict[str, pd.DataFrame] = {}
    for name in TABLES:
        path = Path(directory) / f"{name}.csv"
        if not path.exists():
            raise FileNotFoundError(f"Missing required table: {path}")
        dtype = {c: "string" for c in STRING_COLUMNS[name]}
        tables[name] = pd.read_csv(path, dtype=dtype, keep_default_na=True)
    return tables


def _check(name: str, condition: bool, detail: str = "") -> dict:
    return {"check": name, "status": "PASS" if bool(condition) else "FAIL", "detail": detail}


def validate_dataset(tables: dict[str, pd.DataFrame]) -> list[dict]:
    """Run automated data-quality checks and return one record per check."""
    checks: list[dict] = []

    # ---- structural checks ----
    for name in TABLES:
        df = tables[name]
        missing_cols = [c for c in REQUIRED_COLUMNS[name] if c not in df.columns]
        checks.append(_check(f"{name}: required columns", not missing_cols, f"missing={missing_cols}"))
        pk = {
            "users": "user_id", "merchants": "merchant_id", "products": "product_id", "orders": "order_id",
            "order_items": "order_item_id", "delivery": "delivery_id", "marketing_campaigns": "campaign_id",
            "experiments": "experiment_id",
        }.get(name)
        if pk:
            checks.append(_check(f"{name}: unique primary key {pk}", not df[pk].duplicated().any(),
                                 f"duplicates={int(df[pk].duplicated().sum())}"))
        unexpected_nulls = df[REQUIRED_COLUMNS[name]].isna().sum()
        unexpected_nulls = unexpected_nulls[unexpected_nulls > 0]
        # order cancellation_reason and campaign_id are intentionally nullable
        if name == "orders":
            unexpected_nulls = unexpected_nulls.drop(labels=["cancellation_reason", "campaign_id"], errors="ignore")
        checks.append(_check(f"{name}: no unexpected nulls", len(unexpected_nulls) == 0,
                             f"unexpected={unexpected_nulls.to_dict()}"))

    users, merchants, products = tables["users"], tables["merchants"], tables["products"]
    orders, items, delivery = tables["orders"], tables["order_items"], tables["delivery"]
    campaigns, exps, assigns = tables["marketing_campaigns"], tables["experiments"], tables["experiment_assignments"]

    checks.append(_check("scale: at least 10,000 users", len(users) >= 10_000, f"rows={len(users)}"))
    checks.append(_check("scale: at least 200 merchants", len(merchants) >= 200, f"rows={len(merchants)}"))
    checks.append(_check("scale: at least 1,000 products", len(products) >= 1_000, f"rows={len(products)}"))
    checks.append(_check("scale: at least 50,000 orders", len(orders) >= 50_000, f"rows={len(orders)}"))
    checks.append(_check("scale: at least 100,000 order items", len(items) >= 100_000, f"rows={len(items)}"))
    checks.append(_check("scale: at least 6 months of orders",
                         (pd.to_datetime(orders["order_date"]).max() - pd.to_datetime(orders["order_date"]).min()).days >= 180,
                         f"{orders['order_date'].min()} .. {orders['order_date'].max()}"))

    # ---- domains & referential integrity ----
    checks.append(_check("users: valid city", users["city"].isin(CITIES).all(), f"invalid={int((~users['city'].isin(CITIES)).sum())}"))
    checks.append(_check("merchants: valid category", merchants["category"].isin(CATEGORIES).all(), ""))
    checks.append(_check("merchants: rating in [0, 5]", merchants["rating"].between(0, 5).all(), ""))
    checks.append(_check("products: unit price > 0", (products["unit_price"] > 0).all(), ""))
    checks.append(_check("orders: valid status", orders["status"].isin(["completed", "cancelled", "refunded"]).all(), ""))
    checks.append(_check("orders: FK user exists", orders["user_id"].isin(users["user_id"]).all(), ""))
    checks.append(_check("orders: FK merchant exists", orders["merchant_id"].isin(merchants["merchant_id"]).all(), ""))
    checks.append(_check("orders: FK campaign exists when present",
                         orders.loc[orders["campaign_id"].notna(), "campaign_id"].isin(campaigns["campaign_id"]).all(), ""))
    checks.append(_check("products: FK merchant exists", products["merchant_id"].isin(merchants["merchant_id"]).all(), ""))
    checks.append(_check("order_items: FK order exists", items["order_id"].isin(orders["order_id"]).all(), ""))
    checks.append(_check("order_items: FK product exists", items["product_id"].isin(products["product_id"]).all(), ""))
    checks.append(_check("delivery: FK order exists", delivery["order_id"].isin(orders["order_id"]).all(), ""))
    checks.append(_check("experiment_assignments: FK user exists", assigns["user_id"].isin(users["user_id"]).all(), ""))
    checks.append(_check("experiment_assignments: FK experiment exists", assigns["experiment_id"].isin(exps["experiment_id"]).all(), ""))

    # Every order line must belong to the order's merchant and category must agree.
    item_prod = items.merge(products[["product_id", "merchant_id"]], on="product_id", how="left", validate="many_to_one")
    item_prod = item_prod.merge(orders[["order_id", "merchant_id"]], on="order_id", how="left", suffixes=("_product", "_order"), validate="many_to_one")
    checks.append(_check("order_items: product belongs to order's merchant",
                         (item_prod["merchant_id_product"] == item_prod["merchant_id_order"]).all(), ""))
    orphan_orders = ~orders["order_id"].isin(items["order_id"])
    checks.append(_check("orders: every created order has at least one item", not orphan_orders.any(), f"orphan={int(orphan_orders.sum())}"))

    # ---- date validity ----
    signup = pd.to_datetime(users["signup_date"])
    order_day = pd.to_datetime(orders["order_date"])
    order_ts = pd.to_datetime(orders["order_time"])
    checks.append(_check("dates: signup within simulation window",
                         signup.between(pd.Timestamp(START_DATE), pd.Timestamp(END_DATE)).all(), f"{signup.min()}..{signup.max()}"))
    checks.append(_check("dates: order_date within simulation window",
                         order_day.between(pd.Timestamp(START_DATE), pd.Timestamp(END_DATE)).all(), f"{order_day.min()}..{order_day.max()}"))
    checks.append(_check("dates: order_time date equals order_date", (order_ts.dt.normalize() == order_day).all(), ""))
    order_users = orders[["user_id", "order_date"]].merge(users[["user_id", "signup_date"]], on="user_id", how="left", validate="many_to_one")
    checks.append(_check("dates: no order before user signup",
                         (pd.to_datetime(order_users["order_date"]).values >= pd.to_datetime(order_users["signup_date"]).values).all(), ""))

    # ---- status & null conventions ----
    is_paid = orders["status"].isin(PAID_STATUSES)
    is_cancel = orders["status"].eq("cancelled")
    is_refund = orders["status"].eq("refunded")
    cancelled_rows = orders[is_cancel]
    paid_rows = orders[is_paid]
    checks.append(_check("cancelled: valid reason present", cancelled_rows["cancellation_reason"].isin(CANCEL_REASONS).all(), ""))
    checks.append(_check("non-cancelled: cancellation_reason is null", orders.loc[~is_cancel, "cancellation_reason"].isna().all(), ""))
    checks.append(_check("cancelled: no campaign / discounts / payment / refund",
                         (cancelled_rows[["merchant_discount_amount", "platform_subsidy_amount", "experiment_subsidy_amount", "discount_amount", "paid_amount", "refund_amount", "net_paid_amount"]].fillna(0) == 0).all().all()
                         and cancelled_rows["campaign_id"].isna().all(), ""))
    checks.append(_check("paid: positive paid_amount", (paid_rows["paid_amount"] > 0).all(), ""))
    checks.append(_check("campaign_id present iff platform subsidy > 0",
                         (orders["campaign_id"].notna() == (orders["platform_subsidy_amount"] > 0)).all(), ""))

    # ---- money ledger rules ----
    money_cols = ["original_amount", "merchant_discount_amount", "platform_subsidy_amount", "experiment_subsidy_amount",
                  "discount_amount", "payable_amount", "paid_amount", "refund_amount", "net_paid_amount"]
    checks.append(_check("money: all ledger amounts non-negative & finite",
                         np.isfinite(orders[money_cols].to_numpy(dtype=float)).all() and (orders[money_cols] >= 0).all().all(), ""))
    tol = 0.011
    checks.append(_check("money: discount = sum of three discount components",
                         np.allclose(orders["discount_amount"], orders[["merchant_discount_amount", "platform_subsidy_amount", "experiment_subsidy_amount"]].sum(axis=1), atol=tol), ""))
    checks.append(_check("money: payable = original - discount for paid orders",
                         np.allclose(paid_rows["payable_amount"], paid_rows["original_amount"] - paid_rows["discount_amount"], atol=tol), ""))
    checks.append(_check("money: cancelled payable = original (unpaid quotation)", np.allclose(cancelled_rows["payable_amount"], cancelled_rows["original_amount"], atol=tol), ""))
    checks.append(_check("money: paid_amount = payable for paid orders", np.allclose(paid_rows["paid_amount"], paid_rows["payable_amount"], atol=tol), ""))
    checks.append(_check("money: cancelled paid_amount = 0", (cancelled_rows["paid_amount"] == 0).all(), ""))
    checks.append(_check("money: refund_amount = paid_amount for refunded orders",
                         np.allclose(orders.loc[is_refund, "refund_amount"], orders.loc[is_refund, "paid_amount"], atol=tol), ""))
    checks.append(_check("money: completed orders have zero refund", (orders.loc[orders["status"] == "completed", "refund_amount"] == 0).all(), ""))
    checks.append(_check("money: net_paid = paid_amount - refund_amount",
                         np.allclose(orders["net_paid_amount"], orders["paid_amount"] - orders["refund_amount"], atol=tol), ""))
    checks.append(_check("money: paid_amount <= original_amount", (paid_rows["paid_amount"] <= paid_rows["original_amount"] + tol).all(), ""))

    line_sum = items.groupby("order_id", as_index=False)["line_amount"].sum().rename(columns={"line_amount": "item_sum"})
    rec = orders[["order_id", "original_amount"]].merge(line_sum, on="order_id", how="left")
    checks.append(_check("money: order original_amount = SUM(line_amount), no join fan-out",
                         rec["item_sum"].notna().all() and np.allclose(rec["original_amount"], rec["item_sum"], atol=0.05),
                         f"max_abs_diff={float((rec['original_amount'] - rec['item_sum']).abs().max()):.4f}"))
    checks.append(_check("order_items: quantity/price/line amount valid",
                         (items["quantity"].between(1, 20).all() and (items["unit_price"] > 0).all()
                          and np.allclose(items["line_amount"], items["unit_price"] * items["quantity"], atol=tol)), ""))
    checks.append(_check("order_items: product unit_price matches order line unit_price",
                         np.allclose(item_prod["unit_price"], products.set_index("product_id").loc[item_prod["product_id"], "unit_price"].to_numpy(), atol=tol), ""))

    # ---- delivery rules ----
    paid_ids = set(paid_rows["order_id"])
    delivery_ids = set(delivery["order_id"])
    checks.append(_check("delivery: exactly one record per paid order",
                         delivery["order_id"].is_unique and delivery_ids == paid_ids,
                         f"delivery={len(delivery)} paid={len(paid_ids)} only_paid={len(delivery_ids - paid_ids)} missing={len(paid_ids - delivery_ids)}"))
    checks.append(_check("delivery: no delivery row for cancelled orders", not (set(cancelled_rows["order_id"]) & delivery_ids), ""))
    checks.append(_check("delivery: positive distance and realistic duration",
                         (delivery["distance_km"] > 0).all() and delivery["promised_minutes"].between(15, 180).all()
                         and delivery["actual_minutes"].between(10, 240).all(), ""))
    checks.append(_check("delivery: has late and on-time orders",
                         (delivery["actual_minutes"] > delivery["promised_minutes"]).any()
                         and (delivery["actual_minutes"] <= delivery["promised_minutes"]).any(), "not all on-time"))

    # ---- experiment integrity ----
    checks.append(_check("experiment: one experiment record with expected id", len(exps) == 1 and exps["experiment_id"].iloc[0] == EXPERIMENT_ID, ""))
    checks.append(_check("experiment: each user assigned at most once", not assigns["user_id"].duplicated().any(), f"assigned={len(assigns)}"))
    checks.append(_check("experiment: only treatment/control groups", assigns["group"].isin(["treatment", "control"]).all(), ""))
    grp_counts = assigns["group"].value_counts().to_dict()
    checks.append(_check("experiment: 1:1 balance within +/-1%",
                         abs(grp_counts.get("treatment", 0) - grp_counts.get("control", 0)) / max(1, len(assigns)) <= 0.01,
                         str(grp_counts)))
    assigned_users = assigns.merge(users[["user_id", "signup_date"]], on="user_id", how="left", validate="one_to_one")
    checks.append(_check("experiment: assigned users registered by cutoff",
                         (pd.to_datetime(assigned_users["signup_date"]).max() <= pd.Timestamp("2025-04-30")), str(assigned_users["signup_date"].max())))
    pre_paid = paid_rows.loc[pd.to_datetime(paid_rows["order_date"]).between(pd.Timestamp("2025-03-13"), pd.Timestamp("2025-05-11")), "user_id"].unique()
    checks.append(_check("experiment: assigned users were active buyers in lookback window", set(assigns["user_id"]).issubset(set(pre_paid)),
                         f"assigned_active={len(set(assigns['user_id']) & set(pre_paid))} assigned={len(assigns)}"))
    assign_group = assigns.set_index("user_id")["group"]
    paid_grp = paid_rows["user_id"].map(assign_group)
    exp_offers = paid_rows["experiment_subsidy_amount"] > 0
    exp_window = pd.to_datetime(paid_rows["order_time"]).between(pd.Timestamp(EXPERIMENT_START), pd.Timestamp(EXPERIMENT_END))
    checks.append(_check("experiment: subsidy only for treated users inside experiment window",
                         (paid_grp[exp_offers] == "treatment").all() and exp_window[exp_offers].all(), ""))
    checks.append(_check("experiment: control users never receive experiment subsidy",
                         not (paid_grp.eq("control") & exp_offers.fillna(False)).any(), ""))
    checks.append(_check("experiment: treatment orders in-window get coupon when spend >= 20",
                         _treatment_offer_rule_ok(paid_rows, assign_group), "checked against post-platform-discount spend"))

    return checks


def _treatment_offer_rule_ok(paid_rows: pd.DataFrame, assign_group: pd.Series) -> bool:
    wrk = paid_rows.copy()
    wrk["grp"] = wrk["user_id"].map(assign_group)
    wrk = wrk[wrk["grp"] == "treatment"]
    in_window = pd.to_datetime(wrk["order_time"]).between(pd.Timestamp(EXPERIMENT_START), pd.Timestamp(EXPERIMENT_END))
    wrk = wrk[in_window]
    eligible_spend = wrk["original_amount"] - wrk["merchant_discount_amount"] - wrk["platform_subsidy_amount"] >= 20 - 1e-9
    expected = np.minimum(np.floor(((wrk["original_amount"] - wrk["merchant_discount_amount"] - wrk["platform_subsidy_amount"]) * 0.15 + 1e-9) * 100) / 100, 8.0)
    should_get = eligible_spend
    has = wrk["experiment_subsidy_amount"] > 0
    if not (should_get == has).all():
        return False
    return bool(np.allclose(wrk.loc[should_get, "experiment_subsidy_amount"], expected[should_get], atol=0.011))


def clean_dataset(tables: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    """Trim whitespace / normalise null tokens; preserve every business row."""
    cleaned: dict[str, pd.DataFrame] = {}
    for name, df in tables.items():
        out = df.copy()
        for col in out.select_dtypes(include=["object", "string"]).columns:
            s = out[col].astype("string").str.strip()
            s = s.mask(s.isin(["", "NA", "N/A", "null", "NULL", "None", "nan"]))
            out[col] = s.astype(object).where(s.notna(), None)
        out = out.drop_duplicates()
        cleaned[name] = out.reset_index(drop=True)
    return cleaned


def write_quality(checks: list[dict], directory: Path) -> None:
    out = pd.DataFrame(checks)
    out.to_csv(directory / "data_quality.csv", index=False, encoding="utf-8")
    summary = {
        "total_checks": len(checks),
        "passed": int((out["status"] == "PASS").sum()),
        "failed": int((out["status"] == "FAIL").sum()),
        "status": "PASS" if (out["status"] == "PASS").all() else "FAIL",
        "checks": checks,
    }
    (directory / "data_quality.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> None:
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    tables = load_dataset(RAW_DIR)
    checks = validate_dataset(tables)
    write_quality(checks, PROCESSED_DIR)
    failed = [c for c in checks if c["status"] == "FAIL"]
    for c in failed:
        print("FAIL:", c["check"], "-", c["detail"][:300])
    if failed:
        raise SystemExit(f"{len(failed)} data quality checks failed. See data/processed/data_quality.csv")

    cleaned = clean_dataset(tables)
    for name, df in cleaned.items():
        df.to_csv(PROCESSED_DIR / f"{name}.csv", index=False, encoding="utf-8", float_format="%.2f")
    print(f"Data quality: {len(checks)}/{len(checks)} checks passed.")
    print("Cleaned row counts:", {k: len(v) for k, v in cleaned.items()})
    print("Processed tables written to", PROCESSED_DIR)
    # Expected-null audit: these nulls carry business meaning, not data loss.
    orders = cleaned["orders"]
    print("Expected nulls -> cancellation_reason non-cancelled:",
          int(orders["cancellation_reason"].isna().sum()), "| campaign_id no campaign:",
          int(orders["campaign_id"].isna().sum()))


if __name__ == "__main__":
    main()
