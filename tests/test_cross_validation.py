from __future__ import annotations

from src.analysis.validation import cross_validate


def test_sql_and_pandas_cross_validation_all_pass() -> None:
    table = cross_validate()
    assert len(table) >= 50
    failed = table.loc[~table["passed"]]
    assert failed.empty, failed[["domain", "metric", "python_value", "sql_value", "tolerance"]].to_string(index=False)
    # Ensure the check actually covers all business domains, not only the headline KPIs.
    domains = set(table["domain"])
    assert {"platform_kpi", "delivery_kpis", "repurchase_summary", "cohort_retention",
            "rfm_scores", "rfm_segment_summary", "experiment_overview"} <= domains
