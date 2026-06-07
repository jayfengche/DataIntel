"""Integration test for orchestrator pipeline."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from backend.models.schemas import DatasetColumn, DatasetProfile
from backend.orchestrator.orchestrator import Orchestrator
from backend.storage.database import Storage
from backend.tools.dataset_cache import register_frame


def test_orchestrator_pipeline(tmp_path, monkeypatch) -> None:
    db_path = tmp_path / "test.db"
    storage = Storage(db_path=db_path)
    monkeypatch.setattr("backend.orchestrator.orchestrator.get_storage", lambda: storage)
    monkeypatch.setattr("backend.services.analysis_service.get_storage", lambda: storage)

    session = storage.create_session()
    df = pd.DataFrame(
        {
            "region": ["East", "West", "North", "South"],
            "month": ["2026-01"] * 4,
            "sales": [10000, 12000, 9000, 11000],
            "profit": [1000, 1200, 900, 1100],
        }
    )
    csv_path = tmp_path / "data.csv"
    df.to_csv(csv_path, index=False)

    dataset_id = "ds_test"
    register_frame(dataset_id, df, csv_path)
    profile = DatasetProfile(
        dataset_id=dataset_id,
        file_name="data.csv",
        row_count=4,
        column_count=4,
        columns=[
            DatasetColumn(name="region", inferred_type="string"),
            DatasetColumn(name="month", inferred_type="string"),
            DatasetColumn(name="sales", inferred_type="number"),
            DatasetColumn(name="profit", inferred_type="number"),
        ],
    )

    orch = Orchestrator()
    context = orch.create_and_run(
        session.session_id,
        "请按 region 对比 sales",
        profile,
    )

    assert context.status.value == "completed"
    assert context.analysis_result is not None
    assert context.report_result is not None
    logs = storage.get_logs(context.task_id)
    assert len(logs) >= 3
