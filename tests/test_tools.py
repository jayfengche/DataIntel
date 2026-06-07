"""Tests for DataIntel core tools."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from backend.tools.analysis_tools import detect_anomalies, run_analysis
from backend.tools.data_tools import inspect_schema, read_dataset


@pytest.fixture
def sample_csv(tmp_path: Path) -> Path:
    df = pd.DataFrame(
        {
            "region": ["East", "West", "East", "West"],
            "month": ["2026-01", "2026-01", "2026-02", "2026-02"],
            "sales": [100.0, 120.0, 150.0, 90.0],
            "profit": [10.0, 12.0, 15.0, 9.0],
        }
    )
    path = tmp_path / "sample.csv"
    df.to_csv(path, index=False)
    return path


def test_read_dataset(sample_csv: Path) -> None:
    result = read_dataset({"file_path": str(sample_csv), "preview_rows": 5}, "task_test")
    assert result["row_count"] == 4
    assert result["column_count"] == 4
    assert len(result["columns"]) == 4


def test_inspect_schema(sample_csv: Path) -> None:
    read = read_dataset({"file_path": str(sample_csv)}, "task_test")
    result = inspect_schema({"dataset_id": read["dataset_id"]}, "task_test")
    assert "quality_summary" in result
    assert "sales" in result["quality_summary"]["suspected_metric_columns"]


def test_run_analysis_groupby(sample_csv: Path) -> None:
    read = read_dataset({"file_path": str(sample_csv)}, "task_test")
    result = run_analysis(
        {
            "dataset_id": read["dataset_id"],
            "dimensions": ["region"],
            "metrics": ["sales"],
            "aggregations": ["sum"],
        },
        "task_test",
    )
    assert len(result["rows"]) == 2
    totals = result["totals"]
    assert totals["sum_sales"] == pytest.approx(460.0)


def test_detect_anomalies_mom() -> None:
    rows = [
        {"month": "2026-01", "sales": 100},
        {"month": "2026-02", "sales": 200},
    ]
    result = detect_anomalies(
        {
            "rows": rows,
            "metric": "sales",
            "dimension": "month",
            "method": "mom_threshold",
            "threshold": 0.2,
        },
        "task_test",
    )
    assert len(result["anomalies"]) >= 1


def test_build_chart_limits_items(tmp_path: Path) -> None:
    from backend.config.settings import get_settings
    from backend.tools.viz_tools import build_chart

    rows = [
        {"name": f"项目{i}", "value": float(i)}
        for i in range(30)
    ]
    result = build_chart(
        {
            "chart_type": "bar",
            "title": "测试图表",
            "data": rows,
            "x_field": "name",
            "y_field": "value",
            "max_items": 10,
        },
        "task_chart",
    )
    assert result["chart_config"]["truncated"] is True
    assert result["chart_config"]["displayed_items"] == 10
    assert result["chart_config"]["total_items"] == 30
    assert Path(result["chart_path"]).exists()
