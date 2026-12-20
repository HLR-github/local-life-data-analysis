"""Small helpers for querying the project DuckDB database."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb
import pandas as pd

from src.config import DB_PATH


def get_connection(read_only: bool = True, database: Path | str = DB_PATH) -> duckdb.DuckDBPyConnection:
    """Open a connection to the built DuckDB database."""
    db_path = Path(database)
    if not db_path.exists():
        raise FileNotFoundError(
            f"Database not found: {db_path}. Run `python scripts/run_pipeline.py` first."
        )
    return duckdb.connect(str(db_path), read_only=read_only)


def query_df(sql: str, params: list[Any] | tuple[Any, ...] | None = None,
             read_only: bool = True) -> pd.DataFrame:
    """Run a read query in a short-lived connection and return a DataFrame."""
    con = get_connection(read_only=read_only)
    try:
        return con.execute(sql, list(params or [])).fetchdf()
    finally:
        con.close()


def query_scalar(sql: str, params: list[Any] | tuple[Any, ...] | None = None,
                 read_only: bool = True) -> Any:
    """Run a one-row/one-column query and return the scalar."""
    con = get_connection(read_only=read_only)
    try:
        row = con.execute(sql, list(params or [])).fetchone()
        return None if row is None else row[0]
    finally:
        con.close()
