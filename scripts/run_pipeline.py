"""Rebuild and verify the complete project from the repository root.

    python scripts/run_pipeline.py

Every step is deterministic (seed 20250630).  Use ``--skip-notebooks`` for a
faster rebuild of the data, database, reports and figures.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run_step(label: str, args: list[str]) -> None:
    print(f"\n=== {label} ===", flush=True)
    started = time.perf_counter()
    env = os.environ.copy()
    env.update({"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8", "MPLBACKEND": "Agg"})
    subprocess.run(args, cwd=ROOT, env=env, check=True)
    print(f"--- {label} finished in {time.perf_counter() - started:.1f}s", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-notebooks", action="store_true", help="do not execute the five notebooks")
    parser.add_argument("--skip-tests", action="store_true", help="do not run pytest at the end")
    args = parser.parse_args()
    py = sys.executable

    run_step("1/8 Generate synthetic raw data", [py, "scripts/generate_data.py"])
    run_step("2/8 Validate and clean data", [py, "scripts/clean_data.py"])
    run_step("3/8 Build DuckDB database", [py, "scripts/build_database.py"])
    run_step("4/8 Execute business SQL", [py, "scripts/run_sql.py"])
    run_step("5/8 Analyze randomized experiment", [py, "scripts/run_experiment.py"])
    run_step("6/8 Cross-validate SQL against Pandas", [py, "-m", "src.analysis.validation"])
    run_step("7/8 Build static report figures", [py, "scripts/make_figures.py"])
    if not args.skip_notebooks:
        run_step("8/8 Execute notebooks", [py, "scripts/execute_notebooks.py"])
    if not args.skip_tests:
        run_step(
            "Run tests",
            [py, "-m", "pytest", "tests", "-q", "-p", "no:cacheprovider", "--disable-warnings"],
        )
    print("\nPipeline completed successfully.", flush=True)


if __name__ == "__main__":
    main()
