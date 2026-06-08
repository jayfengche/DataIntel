"""Tests for analysis task model selection."""

from __future__ import annotations

from pathlib import Path

from backend.models.schemas import DatasetColumn, DatasetProfile, TaskContext
from backend.services.analysis_service import AnalysisService
from backend.storage.database import Storage


class DummyOrchestrator:
    def run_task(self, context: TaskContext, progress_callback=None) -> TaskContext:
        return context


def build_profile() -> DatasetProfile:
    return DatasetProfile(
        dataset_id="ds_test_model",
        file_name="data.csv",
        row_count=2,
        column_count=2,
        columns=[
            DatasetColumn(name="region", inferred_type="string"),
            DatasetColumn(name="sales", inferred_type="number"),
        ],
    )


def test_create_task_persists_selected_model(tmp_path: Path, monkeypatch) -> None:
    db_path = tmp_path / "analysis-service.db"
    storage = Storage(db_path=db_path)
    monkeypatch.setattr("backend.services.analysis_service.get_storage", lambda: storage)
    monkeypatch.setattr("backend.services.analysis_service.get_orchestrator", lambda: DummyOrchestrator())

    session = storage.create_session()
    profile = build_profile()
    storage.save_dataset(
        session.session_id,
        profile.file_name,
        str(tmp_path / profile.file_name),
        profile,
    )

    service = AnalysisService()
    context = service.create_task(
        session.session_id,
        "请分析销售额",
        profile.dataset_id,
        run=False,
        follow_up=False,
        llm_model="qwen3.7-plus",
    )

    assert context.llm_model == "qwen3.7-plus"
    stored = storage.get_task(context.task_id)
    assert stored is not None
    assert stored.llm_model == "qwen3.7-plus"


def test_resume_after_clarification_keeps_original_model(tmp_path: Path, monkeypatch) -> None:
    db_path = tmp_path / "analysis-service.db"
    storage = Storage(db_path=db_path)
    monkeypatch.setattr("backend.services.analysis_service.get_storage", lambda: storage)
    monkeypatch.setattr("backend.services.analysis_service.get_orchestrator", lambda: DummyOrchestrator())
    monkeypatch.setattr("backend.memory.session_memory.get_storage", lambda: storage)

    session = storage.create_session()
    profile = build_profile()
    storage.save_dataset(
        session.session_id,
        profile.file_name,
        str(tmp_path / profile.file_name),
        profile,
    )

    service = AnalysisService()
    pending = service.create_task(
        session.session_id,
        "请分析销售额",
        profile.dataset_id,
        run=False,
        follow_up=False,
        llm_model="qwen-plus-2025-07-28",
    )

    resumed = service.resume_after_clarification(pending.task_id, "按地区拆分")

    assert resumed.llm_model == "qwen-plus-2025-07-28"
    stored = storage.get_task(resumed.task_id)
    assert stored is not None
    assert stored.llm_model == "qwen-plus-2025-07-28"


def test_create_task_rejects_unsupported_model(tmp_path: Path, monkeypatch) -> None:
    db_path = tmp_path / "analysis-service.db"
    storage = Storage(db_path=db_path)
    monkeypatch.setattr("backend.services.analysis_service.get_storage", lambda: storage)
    monkeypatch.setattr("backend.services.analysis_service.get_orchestrator", lambda: DummyOrchestrator())

    session = storage.create_session()
    profile = build_profile()
    storage.save_dataset(
        session.session_id,
        profile.file_name,
        str(tmp_path / profile.file_name),
        profile,
    )

    service = AnalysisService()

    try:
        service.create_task(
            session.session_id,
            "请分析销售额",
            profile.dataset_id,
            run=False,
            follow_up=False,
            llm_model="invalid-model",
        )
    except ValueError as exc:
        assert str(exc) == "不支持的模型: invalid-model"
    else:
        raise AssertionError("expected invalid model to be rejected")


def test_resume_after_clarification_rejects_removed_model(tmp_path: Path, monkeypatch) -> None:
    db_path = tmp_path / "analysis-service.db"
    storage = Storage(db_path=db_path)
    monkeypatch.setattr("backend.services.analysis_service.get_storage", lambda: storage)
    monkeypatch.setattr("backend.services.analysis_service.get_orchestrator", lambda: DummyOrchestrator())
    monkeypatch.setattr("backend.memory.session_memory.get_storage", lambda: storage)

    session = storage.create_session()
    profile = build_profile()
    storage.save_dataset(
        session.session_id,
        profile.file_name,
        str(tmp_path / profile.file_name),
        profile,
    )

    legacy_service = AnalysisService()
    legacy_task = legacy_service.create_task(
        session.session_id,
        "请分析销售额",
        profile.dataset_id,
        run=False,
        follow_up=False,
        llm_model="qwen3.6-plus-2026-04-02-plus",
    )
    legacy_task.llm_model = "qwen-mt-flash"
    storage.save_task(legacy_task, profile.dataset_id)

    try:
        legacy_service.resume_after_clarification(legacy_task.task_id, "按地区拆分")
    except ValueError as exc:
        assert str(exc) == "当前任务使用的模型已下线: qwen-mt-flash，请重新提交问题"
    else:
        raise AssertionError("expected removed model to be rejected on clarification")