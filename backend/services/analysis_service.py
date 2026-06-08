"""Business services for datasets and analysis tasks."""

from __future__ import annotations

from pathlib import Path

from backend.config.settings import get_settings
from backend.memory.session_memory import build_conversation_summary, merge_clarification
from backend.models.schemas import DatasetColumn, DatasetProfile, TaskContext, new_id
from backend.orchestrator.orchestrator import get_orchestrator
from backend.storage.database import get_storage
from backend.tools.registry import get_tool_registry

SUPPORTED_ANALYSIS_MODELS: tuple[str, ...] = (
    "qwen3.6-plus-2026-04-02-plus",
    "qwen3.7-plus",
    "qwen-plus-2025-07-28",
)


class DatasetService:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.storage = get_storage()
        self.tools = get_tool_registry()

    def upload(
        self, session_id: str, file_name: str, file_bytes: bytes
    ) -> DatasetProfile:
        suffix = Path(file_name).suffix.lower()
        if suffix not in {".csv", ".xlsx", ".xls"}:
            raise ValueError("仅支持 CSV 或 Excel 文件")

        max_bytes = self.settings.upload_max_file_mb * 1024 * 1024
        if len(file_bytes) > max_bytes:
            raise ValueError(f"文件大小超过 {self.settings.upload_max_file_mb}MB 限制")

        dataset_id = new_id("ds")
        dest = self.settings.uploads_dir / f"{dataset_id}{suffix}"
        dest.write_bytes(file_bytes)

        read_resp = self.tools.execute(
            "read_dataset",
            dataset_id,
            {
                "file_path": str(dest),
                "dataset_id": dataset_id,
                "preview_rows": 20,
            },
        )
        if not read_resp.success or not read_resp.data:
            raise RuntimeError(
                read_resp.error.message if read_resp.error else "读取数据集失败"
            )

        inspect_resp = self.tools.execute(
            "inspect_schema",
            dataset_id,
            {"dataset_id": dataset_id},
        )
        quality = inspect_resp.data.get("quality_summary", {}) if inspect_resp.data else {}

        profile = DatasetProfile(
            dataset_id=read_resp.data["dataset_id"],
            file_name=file_name,
            row_count=read_resp.data["row_count"],
            column_count=read_resp.data["column_count"],
            columns=[DatasetColumn(**c) for c in read_resp.data["columns"]],
            preview_rows=read_resp.data.get("preview_rows", []),
            quality_summary=quality,
        )

        self.storage.save_dataset(session_id, file_name, str(dest), profile)

        session = self.storage.get_session(session_id)
        if session:
            session.active_dataset_id = profile.dataset_id
            self.storage.update_session(session)

        return profile


class AnalysisService:
    def __init__(self) -> None:
        self.storage = get_storage()
        self.orchestrator = get_orchestrator()

    def create_task(
        self,
        session_id: str,
        question: str,
        dataset_id: str,
        run: bool = True,
        *,
        follow_up: bool = True,
        prior_question: str | None = None,
        llm_model: str | None = None,
        progress_callback=None,
    ) -> TaskContext:
        if llm_model is not None and llm_model not in SUPPORTED_ANALYSIS_MODELS:
            raise ValueError(f"不支持的模型: {llm_model}")

        dataset_info = self.storage.get_dataset(dataset_id)
        if not dataset_info:
            raise ValueError(f"数据集不存在: {dataset_id}")

        profile, _ = dataset_info
        summary = build_conversation_summary(session_id) if follow_up else ""

        final_question = question
        if prior_question:
            final_question = merge_clarification(prior_question, question)

        context = TaskContext(
            session_id=session_id,
            task_id=new_id("task"),
            user_question=final_question,
            llm_model=llm_model,
            dataset=profile,
            conversation_summary=summary,
        )
        self.storage.save_task(context, dataset_id)

        if run:
            context = self.orchestrator.run_task(context, progress_callback=progress_callback)
        return context

    def resume_after_clarification(
        self,
        task_id: str,
        clarification_answer: str,
        *,
        progress_callback=None,
    ) -> TaskContext:
        context = self.storage.get_task(task_id)
        if not context:
            raise ValueError(f"任务不存在: {task_id}")
        if not context.dataset:
            raise ValueError("任务未绑定数据集")
        if context.llm_model is not None and context.llm_model not in SUPPORTED_ANALYSIS_MODELS:
            raise ValueError(f"当前任务使用的模型已下线: {context.llm_model}，请重新提交问题")

        answer = clarification_answer.strip()
        if not answer:
            raise ValueError("补充说明不能为空")

        merged = merge_clarification(context.user_question, answer)
        summary = build_conversation_summary(context.session_id)
        summary = (
            f"{summary}\n用户已补充说明: {answer}".strip()
            if summary
            else f"用户已补充说明: {answer}"
        )
        new_context = TaskContext(
            session_id=context.session_id,
            task_id=new_id("task"),
            user_question=merged,
            llm_model=context.llm_model,
            dataset=context.dataset,
            conversation_summary=summary,
        )
        self.storage.save_task(new_context, context.dataset.dataset_id)
        return self.orchestrator.run_task(
            new_context, progress_callback=progress_callback
        )

    def get_task(self, task_id: str) -> TaskContext | None:
        return self.storage.get_task(task_id)

    def get_logs(self, task_id: str):
        return self.storage.get_logs(task_id)


_dataset_service: DatasetService | None = None
_analysis_service: AnalysisService | None = None


def get_dataset_service() -> DatasetService:
    global _dataset_service
    if _dataset_service is None:
        _dataset_service = DatasetService()
    return _dataset_service


def get_analysis_service() -> AnalysisService:
    global _analysis_service
    if _analysis_service is None:
        _analysis_service = AnalysisService()
    return _analysis_service
