"""Create the DuckDB analytical database from cleaned CSV tables.

Usage:
    python scripts/build_database.py

The database is rebuilt from scratch on every run so it is deterministic.
Run scripts/generate_data.py and scripts/clean_data.py first.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.config import DB_PATH, PROCESSED_DIR, RAW_DIR  # noqa: E402

SCHEMA = """
CREATE TABLE users (
    user_id VARCHAR PRIMARY KEY,
    signup_date DATE NOT NULL,
    city VARCHAR NOT NULL,
    age_group VARCHAR NOT NULL,
    income_band VARCHAR NOT NULL,
    acquisition_channel VARCHAR NOT NULL
);
CREATE TABLE merchants (
    merchant_id VARCHAR PRIMARY KEY,
    merchant_name VARCHAR NOT NULL,
    category VARCHAR NOT NULL,
    city VARCHAR NOT NULL,
    district VARCHAR NOT NULL,
    rating DOUBLE NOT NULL,
    commission_rate DOUBLE NOT NULL,
    joined_date DATE NOT NULL
);
CREATE TABLE products (
    product_id VARCHAR PRIMARY KEY,
    merchant_id VARCHAR NOT NULL REFERENCES merchants(merchant_id),
    product_name VARCHAR NOT NULL,
    category VARCHAR NOT NULL,
    unit_price DOUBLE NOT NULL
);
CREATE TABLE marketing_campaigns (
    campaign_id VARCHAR PRIMARY KEY,
    campaign_name VARCHAR NOT NULL,
    campaign_type VARCHAR NOT NULL,
    target_segment VARCHAR NOT NULL,
    start_time TIMESTAMP NOT NULL,
    end_time TIMESTAMP NOT NULL,
    discount_type VARCHAR NOT NULL,
    discount_value DOUBLE NOT NULL,
    min_spend DOUBLE NOT NULL,
    max_discount DOUBLE NOT NULL,
    budget_amount DOUBLE NOT NULL,
    channel VARCHAR NOT NULL
);
CREATE TABLE experiments (
    experiment_id VARCHAR PRIMARY KEY,
    experiment_name VARCHAR NOT NULL,
    start_time TIMESTAMP NOT NULL,
    end_time TIMESTAMP NOT NULL,
    assignment_unit VARCHAR NOT NULL,
    treatment_rule VARCHAR NOT NULL,
    control_rule VARCHAR NOT NULL,
    primary_metric VARCHAR NOT NULL,
    eligibility_rule VARCHAR NOT NULL,
    notes VARCHAR NOT NULL
);
CREATE TABLE experiment_assignments (
    experiment_id VARCHAR NOT NULL REFERENCES experiments(experiment_id),
    user_id VARCHAR NOT NULL REFERENCES users(user_id),
    "group" VARCHAR NOT NULL,
    assigned_at TIMESTAMP NOT NULL,
    stratum VARCHAR NOT NULL,
    PRIMARY KEY (experiment_id, user_id)
);
CREATE TABLE orders (
    order_id VARCHAR PRIMARY KEY,
    user_id VARCHAR NOT NULL REFERENCES users(user_id),
    merchant_id VARCHAR NOT NULL REFERENCES merchants(merchant_id),
    order_time TIMESTAMP NOT NULL,
    order_date DATE NOT NULL,
    status VARCHAR NOT NULL,
    cancellation_reason VARCHAR,
    campaign_id VARCHAR REFERENCES marketing_campaigns(campaign_id),
    original_amount DOUBLE NOT NULL,
    merchant_discount_amount DOUBLE NOT NULL,
    platform_subsidy_amount DOUBLE NOT NULL,
    experiment_subsidy_amount DOUBLE NOT NULL,
    discount_amount DOUBLE NOT NULL,
    payable_amount DOUBLE NOT NULL,
    paid_amount DOUBLE NOT NULL,
    refund_amount DOUBLE NOT NULL,
    net_paid_amount DOUBLE NOT NULL
);
CREATE TABLE order_items (
    order_item_id VARCHAR PRIMARY KEY,
    order_id VARCHAR NOT NULL REFERENCES orders(order_id),
    product_id VARCHAR NOT NULL REFERENCES products(product_id),
    quantity INTEGER NOT NULL,
    unit_price DOUBLE NOT NULL,
    line_amount DOUBLE NOT NULL
);
CREATE TABLE delivery (
    delivery_id VARCHAR PRIMARY KEY,
    order_id VARCHAR NOT NULL UNIQUE REFERENCES orders(order_id),
    rider_id VARCHAR NOT NULL,
    distance_km DOUBLE NOT NULL,
    promised_minutes INTEGER NOT NULL,
    actual_minutes INTEGER NOT NULL
);

CREATE VIEW vw_paid_orders AS
SELECT * FROM orders WHERE status IN ('completed', 'refunded');

CREATE VIEW vw_order_delivery AS
SELECT
    o.order_id, o.user_id, o.merchant_id, o.order_time, o.order_date, o.status,
    o.campaign_id, o.original_amount, o.paid_amount, o.net_paid_amount,
    o.platform_subsidy_amount, o.experiment_subsidy_amount,
    d.delivery_id, d.rider_id, d.distance_km, d.promised_minutes, d.actual_minutes,
    d.actual_minutes - d.promised_minutes AS delay_minutes,
    CASE WHEN d.actual_minutes > d.promised_minutes THEN 1 ELSE 0 END AS is_late
FROM orders o
JOIN delivery d ON o.order_id = d.order_id;
"""

TABLES = [
    "users", "merchants", "products", "marketing_campaigns", "experiments",
    "experiment_assignments", "orders", "order_items", "delivery",
]


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def build_database(db_path: Path = DB_PATH, processed_dir: Path = PROCESSED_DIR) -> dict:
    for tbl in TABLES:
        if not (processed_dir / f"{tbl}.csv").exists():
            raise FileNotFoundError(f"Missing processed table {tbl}. Run scripts/clean_data.py first.")
    db_path.parent.mkdir(parents=True, exist_ok=True)
    # Explicitly remove only the project database and its WAL.
    for p in (db_path, Path(str(db_path) + ".wal")):
        if p.exists():
            p.unlink()
    con = duckdb.connect(str(db_path))
    try:
        con.execute(SCHEMA)
        for tbl in TABLES:
            csv = (processed_dir / f"{tbl}.csv").resolve().as_posix()
            col_info = con.execute(f"DESCRIBE SELECT * FROM {tbl}").fetchall()
            cols = ", ".join('"' + r[0] + '"' for r in col_info)
            con.execute(f"INSERT INTO {tbl} ({cols}) SELECT {cols} FROM read_csv_auto('{csv}', header=true)")
        # A cheap ANALYZE keeps joins responsive for the dashboard.
        con.execute("ANALYZE")
        counts = {t: int(con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]) for t in TABLES}
        con.execute("CHECKPOINT")
    finally:
        con.close()
    manifest = {
        "database": str(db_path.name),
        "duckdb_version": duckdb.__version__,
        "table_counts": counts,
        "processed_csv_sha256": {t: _sha256(processed_dir / f"{t}.csv") for t in TABLES},
    }
    (db_path.parent / "database_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return manifest


def main() -> None:
    manifest = build_database()
    print("DuckDB database built:", DB_PATH)
    print("Table counts:", manifest["table_counts"])
    print("DuckDB version:", manifest["duckdb_version"])


if __name__ == "__main__":
    main()
