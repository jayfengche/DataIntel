"""Core domain models and schemas."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex[:12]}"


class TaskStatus(str, Enum):
    CREATED = "created"
    UNDERSTOOD = "understood"
    ANALYZED = "analyzed"
    REPORTED = "reported"
    COMPLETED = "completed"
    FAILED = "failed"
    NEED_CLARIFICATION = "need_clarification"


class ToolError(BaseModel):
    code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class ToolResponse(BaseModel):
    request_id: str
    task_id: str
    tool_name: str
    success: bool
    data: dict[str, Any] | None = None
    error: ToolError | None = None
    duration_ms: int = 0
    timestamp: datetime = Field(default_factory=utc_now)


class ExecutionLogEntry(BaseModel):
    log_id: str = Field(default_factory=lambda: new_id("log"))
    task_id: str
    step_name: str
    actor_type: str
    actor_name: str
    input_summary: dict[str, Any] = Field(default_factory=dict)
    output_summary: dict[str, Any] = Field(default_factory=dict)
    status: str = "success"
    duration_ms: int = 0
    error_message: str | None = None
    created_at: datetime = Field(default_factory=utc_now)


class DatasetColumn(BaseModel):
    name: str
    inferred_type: str


class DatasetProfile(BaseModel):
    dataset_id: str
    file_name: str
    row_count: int
    column_count: int
    columns: list[DatasetColumn]
    preview_rows: list[dict[str, Any]] = Field(default_factory=list)
    quality_summary: dict[str, Any] = Field(default_factory=dict)


class UnderstandingOutput(BaseModel):
    intent: str
    metrics: list[str] = Field(default_factory=list)
    dimensions: list[str] = Field(default_factory=list)
    filters: list[dict[str, Any]] = Field(default_factory=list)
    time_granularity: str | None = None
    need_clarification: bool = False
    clarification_question: str | None = None
    analysis_plan: list[str] = Field(default_factory=list)
    chart_type: str = "bar"


class AnalysisOutput(BaseModel):
    summary_metrics: dict[str, Any] = Field(default_factory=dict)
    tables: list[dict[str, Any]] = Field(default_factory=list)
    anomalies: list[dict[str, Any]] = Field(default_factory=list)
    chart_specs: list[dict[str, Any]] = Field(default_factory=list)


class ReportOutput(BaseModel):
    headline: str
    highlights: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    report_markdown: str


class TaskContext(BaseModel):
    session_id: str
    task_id: str
    trace_id: str = Field(default_factory=lambda: new_id("trace"))
    user_question: str
    llm_model: str | None = None
    dataset: DatasetProfile | None = None
    conversation_summary: str = ""
    plan: UnderstandingOutput | None = None
    analysis_result: AnalysisOutput | None = None
    report_result: ReportOutput | None = None
    status: TaskStatus = TaskStatus.CREATED
    error_message: str | None = None
    chart_paths: list[str] = Field(default_factory=list)


class SessionSnapshot(BaseModel):
    session_id: str
    active_dataset_id: str | None = None
    latest_task_id: str | None = None
    latest_summary: str = ""
    status: str = "active"
    updated_at: datetime = Field(default_factory=utc_now)


class ConversationTurn(BaseModel):
    turn_id: str = Field(default_factory=lambda: new_id("turn"))
    session_id: str
    task_id: str | None = None
    user_message: str
    system_response: str
    created_at: datetime = Field(default_factory=utc_now)


class ApiResponse(BaseModel):
    success: bool
    data: Any = None
    error: ToolError | None = None
    meta: dict[str, Any] = Field(default_factory=dict)
