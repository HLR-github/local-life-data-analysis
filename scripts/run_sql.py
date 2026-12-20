"""Execute every modular SQL query and export each result to CSV.

Usage:
    python scripts/run_sql.py                 # run all SQL files
    python scripts/run_sql.py --only business_overview

Each sql/*.sql file contains one or more SELECT statements separated by a header
line of the form ``-- @query: query_name``. Query names are globally unique,
become CSV/Parquet-free snapshots in reports/sql_results/ and are referenced by
tests, notebooks and the Streamlit dashboard.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.config import DB_PATH, SQL_DIR, SQL_RESULTS_DIR  # noqa: E402
from src.database import query_df  # noqa: E402

SQL_FILES = ["business_overview", "user_analysis", "merchant_analysis", "delivery_analysis", "marketing_analysis"]
QUERY_HEADER = re.compile(r"^--\s*@query:\s*([A-Za-z_][A-Za-z0-9_]*)\s*$", re.MULTILINE)


def parse_sql_file(path: Path) -> list[tuple[str, str]]:
    text = path.read_text(encoding="utf-8")
    matches = list(QUERY_HEADER.finditer(text))
    if not matches:
        raise ValueError(f"No '-- @query: name' markers found in {path}")
    queries: list[tuple[str, str]] = []
    for i, m in enumerate(matches):
        name = m.group(1)
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        sql = text[m.end():end].strip()
        # Remove trailing semicolon comments-only lines for cleanliness.
        sql = sql.rstrip().rstrip(";").strip()
        if not sql:
            raise ValueError(f"Empty SQL query {name} in {path}")
        queries.append((name, sql))
    return queries


def discover_queries(sql_dir: Path = SQL_DIR) -> list[tuple[str, str, str]]:
    """Return (module, query_name, sql) across all modular SQL files."""
    found: list[tuple[str, str, str]] = []
    seen: dict[str, str] = {}
    for module in SQL_FILES:
        path = sql_dir / f"{module}.sql"
        if not path.exists():
            raise FileNotFoundError(path)
        for name, sql in parse_sql_file(path):
            if name in seen:
                raise ValueError(f"Duplicate query name {name} in {module} and {seen[name]}")
            seen[name] = module
            found.append((module, name, sql))
    return found


def run_all(only: str | None = None, database: Path = DB_PATH, out_dir: Path = SQL_RESULTS_DIR) -> dict[str, dict]:
    out_dir.mkdir(parents=True, exist_ok=True)
    if only:
        path = SQL_DIR / f"{only}.sql"
        queries = [(only, name, sql) for name, sql in parse_sql_file(path)]
        seen: set[str] = set()
        for _, name, _ in queries:
            if name in seen:
                raise ValueError(f"Duplicate query {name} in {only}")
            seen.add(name)
    else:
        queries = discover_queries()
    summary: dict[str, dict] = {}
    for module, name, sql in queries:
        try:
            df = query_df(sql)
        except Exception as exc:  # add module/query context without swallowing the error
            raise RuntimeError(f"SQL query '{name}' in module '{module}' failed: {exc}") from exc
        df.to_csv(out_dir / f"{name}.csv", index=False, encoding="utf-8")
        summary[name] = {"module": module, "rows": int(len(df)), "columns": list(df.columns)}
        print(f"OK  {module:18s} {name:34s} rows={len(df):>6d} cols={len(df.columns)}")
    # Merge with existing manifest when running one module at a time.
    manifest_path = out_dir / "_manifest.json"
    existing = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    existing.update(summary)
    manifest_path.write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Executed {len(summary)} queries. Results -> {out_dir}")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", choices=SQL_FILES, default=None)
    args = parser.parse_args()
    run_all(only=args.only)


if __name__ == "__main__":
    main()
