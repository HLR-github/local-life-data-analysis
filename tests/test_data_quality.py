from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest


ROOT = Path(__file__).resolve().parents[1]


def test_generation_manifest_is_synthetic_seeded_and_complete(processed) -> None:
    manifest = json.loads((ROOT / "data/raw/_generation_manifest.json").read_text(encoding="utf-8"))
    assert manifest["seed"] == 20250630
    assert "SYNTHETIC DATA" in manifest["dataset"]
    assert manifest["period_start"] == "2025-01-01" and manifest["period_end"] == "2025-06-30"
    actual = {k: len(v) for k, v in processed.items()}
    for table, n in manifest["row_counts"].items():
        assert actual[table] == n
    assert actual["users"] >= 10_000 and actual["merchants"] >= 200
    assert actual["products"] >= 1_000 and actual["orders"] >= 50_000
    assert actual["order_items"] >= 100_000
    notice = (ROOT / "data/raw/SYNTHETIC_DATA_NOTICE.txt").read_text(encoding="utf-8").lower()
    assert "synthetic" in notice and "not" in notice


@pytest.mark.parametrize("table,key", [
    ("users", "user_id"), ("merchants", "merchant_id"), ("products", "product_id"),
    ("orders", "order_id"), ("order_items", "order_item_id"), ("delivery", "delivery_id"),
    ("marketing_campaigns", "campaign_id"), ("experiments", "experiment_id"),
])
def test_primary_keys_are_unique_and_not_null(processed, table, key) -> None:
    s = processed[table][key]
    assert s.notna().all()
    assert not s.duplicated().any()


def test_relational_integrity_across_all_foreign_keys(processed) -> None:
    t = processed
    # Explicit ID sets keep each relationship readable.
    user_ids, merchant_ids = set(t["users"].user_id), set(t["merchants"].merchant_id)
    product_ids, order_ids = set(t["products"].product_id), set(t["orders"].order_id)
    campaign_ids, experiment_ids = set(t["marketing_campaigns"].campaign_id), set(t["experiments"].experiment_id)
    assert set(t["products"].merchant_id) <= merchant_ids
    assert set(t["orders"].user_id) <= user_ids
    assert set(t["orders"].merchant_id) <= merchant_ids
    assert set(t["orders"].campaign_id.dropna()) <= campaign_ids
    assert set(t["order_items"].order_id) <= order_ids
    assert set(t["order_items"].product_id) <= product_ids
    assert set(t["delivery"].order_id) <= order_ids
    assert set(t["experiment_assignments"].experiment_id) <= experiment_ids
    assert set(t["experiment_assignments"].user_id) <= user_ids


def test_every_order_has_items_for_the_same_merchant_and_value_reconciles(processed) -> None:
    orders, items, products = processed["orders"], processed["order_items"], processed["products"]
    joined = items.merge(orders[["order_id", "merchant_id"]], on="order_id", validate="many_to_one")
    joined = joined.merge(products[["product_id", "merchant_id"]], on="product_id", validate="many_to_one",
                          suffixes=("_order", "_product"))
    assert (joined["merchant_id_order"] == joined["merchant_id_product"]).all()
    assert (joined["line_amount"] - joined["quantity"] * joined["unit_price"]).abs().max() < 0.011
    totals = items.groupby("order_id", as_index=False)["line_amount"].sum()
    merged = orders[["order_id", "original_amount"]].merge(totals, on="order_id", how="left", validate="one_to_one")
    assert merged["line_amount"].notna().all()
    assert (merged["original_amount"] - merged["line_amount"]).abs().max() < 0.015
    assert (items["quantity"] > 0).all()


def test_order_status_amount_refund_and_discount_definitions(processed) -> None:
    o = processed["orders"]
    paid = o["status"].isin(["completed", "refunded"])
    assert set(o["status"]) == {"completed", "refunded", "cancelled"}
    assert (o.loc[paid, "original_amount"] > 0).all()
    assert (o.loc[paid, "paid_amount"] <= o.loc[paid, "original_amount"] + 0.011).all()
    # Cancelled orders contribute no paid/GMV/refund values.
    cancelled = ~paid
    for col in ("paid_amount", "refund_amount", "net_paid_amount", "discount_amount"):
        assert (o.loc[cancelled, col].abs() < 0.011).all()
    # Discount components add up; payable = original - total discount; paid = payable.
    components = o[["merchant_discount_amount", "platform_subsidy_amount", "experiment_subsidy_amount"]].sum(axis=1)
    assert (components - o["discount_amount"]).abs().max() < 0.011
    assert (o["payable_amount"] - (o["original_amount"] - o["discount_amount"])).abs().max() < 0.011
    assert (o.loc[paid, "payable_amount"] - o.loc[paid, "paid_amount"]).abs().max() < 0.011
    assert (o["net_paid_amount"] - (o["paid_amount"] - o["refund_amount"])).abs().max() < 0.011
    assert (o["refund_amount"] >= 0).all()
    # Refund orders are fully refunded (no partial-refund claim is made).
    refunded = o["status"] == "refunded"
    assert (o.loc[refunded, "refund_amount"] > 0).all()
    assert (o.loc[~refunded, "refund_amount"] == 0).all()
    assert (o.loc[refunded, "net_paid_amount"].abs() < 0.011).all()


def test_delivery_covers_paid_orders_once_with_positive_durations(processed) -> None:
    o, d = processed["orders"], processed["delivery"]
    assert not d["order_id"].duplicated().any() and not d["delivery_id"].duplicated().any()
    paid_ids = set(o.loc[o.status.isin(["completed", "refunded"]), "order_id"])
    assert set(d["order_id"]) == paid_ids
    assert len(d) == len(paid_ids)
    assert (d["actual_minutes"] > 0).all() and (d["promised_minutes"] > 0).all()
    assert (d["distance_km"] > 0).all()
    assert ((d["actual_minutes"] > d["promised_minutes"]).mean() > 0.1)
    assert d["actual_minutes"].nunique() > 20


def test_time_windows_campaigns_and_scale(processed) -> None:
    t = processed
    assert pd.to_datetime(t["users"].signup_date).between("2025-01-01", "2025-06-30").all()
    assert pd.to_datetime(t["orders"].order_date).between("2025-01-01", "2025-06-30").all()
    order_months = pd.to_datetime(t["orders"].order_date).dt.to_period("M").nunique()
    assert order_months >= 6
    campaigns = t["marketing_campaigns"]
    assert len(campaigns) >= 4
    assert pd.to_datetime(campaigns["start_time"]).lt(pd.to_datetime(campaigns["end_time"])).all()
    assert (campaigns["budget_amount"] > 0).all()
    # A handful of designed associations rather than independent random columns.
    assert t["orders"]["merchant_id"].nunique() >= 200
    merchant_counts = t["orders"].groupby("merchant_id").size()
    assert merchant_counts.max() > 2 * merchant_counts.median()
    assert t["users"]["city"].nunique() >= 5


def test_written_quality_check_has_no_failures_and_checks_are_substantive() -> None:
    q = json.loads((ROOT / "data/processed/data_quality.json").read_text(encoding="utf-8"))
    assert q["status"] == "PASS" and q["failed"] == 0 and q["total_checks"] == len(q["checks"]) >= 50
    assert all(c["status"] == "PASS" for c in q["checks"])
    text = " ".join(c["check"] for c in q["checks"]).lower()
    for phrase in ("fk ", "at least one item", "experiment", "date", "refund"):
        assert phrase in text
