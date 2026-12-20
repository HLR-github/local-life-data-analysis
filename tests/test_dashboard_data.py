"""Time-scope guarantees of the numbers rendered by the Streamlit dashboard."""

from __future__ import annotations

import pandas as pd
import pytest

from dashboard import data


@pytest.fixture(scope="module")
def dashboard_tables() -> dict[str, pd.DataFrame]:
    # Use the exact typed tables the Streamlit app reads from DuckDB, rather
    # than the string-typed Parquet artefacts.
    return data.load_database()


def test_dashboard_rfm_as_of_does_not_use_future_orders(
    dashboard_tables: dict[str, pd.DataFrame],
) -> None:
    orders = dashboard_tables["orders"]
    paid = orders.loc[orders["status"].isin(data.PAID_STATUSES)].copy()
    paid["order_date"] = pd.to_datetime(paid["order_date"])
    # Pick a real early customer with plenty of later activity, so including
    # future orders would visibly change both frequency and monetary scores.
    by_user = paid.groupby("user_id")["order_date"].agg(["min", "max", "count"])
    eligible = by_user.loc[
        (by_user["min"] <= pd.Timestamp("2025-01-20"))
        & (by_user["max"] >= pd.Timestamp("2025-06-01"))
        & (by_user["count"] >= 4)
    ]
    user_id = str(eligible.index[0])
    selected_users = dashboard_tables["users"].loc[dashboard_tables["users"]["user_id"] == user_id]
    history = orders.loc[orders["user_id"] == user_id].copy()
    _, early_summary = data.user_retention_and_rfm(
        selected_users, history, pd.Timestamp("2025-01-20")
    )
    late, _ = data.user_retention_and_rfm(
        selected_users, history, pd.Timestamp("2025-06-30")
    )
    expected_early = paid.loc[
        (paid["user_id"] == user_id) & (paid["order_date"] <= pd.Timestamp("2025-01-20"))
    ]
    assert len(expected_early) >= 1
    assert len(expected_early) < len(late)
    # The displayed monetary total is reproducible from paid orders only up to
    # the selected end date (not from the later end date's data).
    expected_total = expected_early["paid_amount"].sum()
    assert early_summary["paid_amount"].sum() == pytest.approx(expected_total)


def test_dashboard_date_and_merchant_filters(
    dashboard_tables: dict[str, pd.DataFrame],
) -> None:
    start = pd.Timestamp("2025-02-01")
    end = pd.Timestamp("2025-02-28")
    city = str(dashboard_tables["merchants"]["city"].iloc[0])
    scoped = data.select_orders(dashboard_tables, start_date=start, end_date=end, merchant_cities=[city])
    assert not scoped.empty
    assert scoped["order_date"].min() >= start
    assert scoped["order_date"].max() <= end
    city_ids = set(dashboard_tables["merchants"].loc[dashboard_tables["merchants"]["city"] == city, "merchant_id"])
    assert set(scoped["merchant_id"]) <= city_ids
    # An explicit empty user whitelist means no users, not "all users".
    assert data.select_orders(dashboard_tables, user_ids=[]).empty
