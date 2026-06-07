"""FastAPI application and routes."""

from __future__ import annotations

import backend.bootstrap  # noqa: F401 - load .env before settings
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.models.schemas import ApiResponse, ToolError, new_id
from backend.services.analysis_service import get_analysis_service, get_dataset_service
from backend.services.chat_service import get_chat_service
from backend.services.session_service import get_session_service
from backend.storage.database import get_storage

app = FastAPI(title="DataIntel API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _meta() -> dict[str, Any]:
    return {
        "request_id": new_id("req"),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


class AnalyzeRequest(BaseModel):
    session_id: str
    dataset_id: str
    question: str
    run: bool = True
    prior_question: str | None = None
    llm_model: str | None = None


class ClarifyRequest(BaseModel):
    task_id: str
    clarification_answer: str


class ChatRequest(BaseModel):
    session_id: str
    question: str
    llm_model: str | None = None


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/sessions")
def create_session() -> ApiResponse:
    storage = get_storage()
    snapshot = storage.create_session()
    return ApiResponse(success=True, data=snapshot.model_dump(), meta=_meta())


@app.get("/sessions")
def list_sessions(limit: int = 50) -> ApiResponse:
    sessions = get_session_service().list_sessions(limit=limit)
    return ApiResponse(success=True, data=sessions, meta=_meta())


@app.get("/sessions/{session_id}")
def get_session_detail(session_id: str) -> ApiResponse:
    workspace = get_storage().get_session_workspace(session_id)
    if not workspace:
        return ApiResponse(
            success=False,
            error=ToolError(code="NOT_FOUND", message="会话不存在"),
            meta=_meta(),
        )
    return ApiResponse(success=True, data=workspace, meta=_meta())


@app.post("/sessions/{session_id}/activate")
def activate_session(session_id: str) -> ApiResponse:
    try:
        workspace = get_session_service().load_workspace(session_id)
        return ApiResponse(success=True, data=workspace, meta=_meta())
    except ValueError as exc:
        return ApiResponse(
            success=False,
            error=ToolError(code="NOT_FOUND", message=str(exc)),
            meta=_meta(),
        )


@app.post("/datasets/upload")
async def upload_dataset(session_id: str, file: UploadFile = File(...)) -> ApiResponse:
    try:
        content = await file.read()
        profile = get_dataset_service().upload(
            session_id, file.filename or "upload.csv", content
        )
        return ApiResponse(success=True, data=profile.model_dump(), meta=_meta())
    except ValueError as exc:
        return ApiResponse(
            success=False,
            error=ToolError(code="INVALID_INPUT", message=str(exc)),
            meta=_meta(),
        )
    except Exception as exc:
        return ApiResponse(
            success=False,
            error=ToolError(code="UPLOAD_FAILED", message=str(exc)),
            meta=_meta(),
        )


@app.get("/datasets/{dataset_id}/profile")
def get_dataset_profile(dataset_id: str) -> ApiResponse:
    info = get_storage().get_dataset(dataset_id)
    if not info:
        return ApiResponse(
            success=False,
            error=ToolError(code="NOT_FOUND", message="数据集不存在"),
            meta=_meta(),
        )
    profile, _ = info
    return ApiResponse(success=True, data=profile.model_dump(), meta=_meta())


@app.post("/analysis/tasks")
def create_analysis_task(body: AnalyzeRequest) -> ApiResponse:
    try:
        context = get_analysis_service().create_task(
            body.session_id,
            body.question,
            body.dataset_id,
            run=body.run,
            prior_question=body.prior_question,
            llm_model=body.llm_model,
        )
        return ApiResponse(success=True, data=context.model_dump(), meta=_meta())
    except Exception as exc:
        return ApiResponse(
            success=False,
            error=ToolError(code="TASK_FAILED", message=str(exc)),
            meta=_meta(),
        )


@app.post("/analysis/tasks/clarify")
def clarify_task(body: ClarifyRequest) -> ApiResponse:
    try:
        context = get_analysis_service().resume_after_clarification(
            body.task_id, body.clarification_answer
        )
        return ApiResponse(success=True, data=context.model_dump(), meta=_meta())
    except Exception as exc:
        return ApiResponse(
            success=False,
            error=ToolError(code="CLARIFY_FAILED", message=str(exc)),
            meta=_meta(),
        )


@app.post("/chat/ask")
def ask_general_chat(body: ChatRequest) -> ApiResponse:
    try:
        turn = get_chat_service().ask(
            body.session_id,
            body.question,
            llm_model=body.llm_model,
        )
        return ApiResponse(
            success=True,
            data={"answer": turn.system_response, "turn": turn.model_dump()},
            meta=_meta(),
        )
    except Exception as exc:
        return ApiResponse(
            success=False,
            error=ToolError(code="CHAT_FAILED", message=str(exc)),
            meta=_meta(),
        )


@app.get("/sessions/{session_id}/tasks")
def list_session_tasks(session_id: str, limit: int = 50) -> ApiResponse:
    tasks = get_session_service().list_tasks(session_id, limit=limit)
    return ApiResponse(success=True, data=tasks, meta=_meta())


@app.get("/sessions/{session_id}/turns")
def get_session_turns(session_id: str, limit: int = 20) -> ApiResponse:
    turns = get_storage().get_turns(session_id, limit=limit)
    return ApiResponse(
        success=True,
        data=[t.model_dump() for t in turns],
        meta=_meta(),
    )


@app.get("/llm/status")
def llm_status() -> ApiResponse:
    from backend.config.llm_settings import load_llm_config

    cfg = load_llm_config()
    return ApiResponse(
        success=True,
        data={
            "available": cfg.is_available,
            "provider": cfg.provider,
            "base_url": cfg.base_url,
            "model_default": cfg.model_default,
            "model_understanding": cfg.model_understanding or cfg.model_default,
            "model_report": cfg.model_report or cfg.model_default,
        },
        meta=_meta(),
    )


@app.get("/analysis/tasks/{task_id}")
def get_task(task_id: str) -> ApiResponse:
    context = get_analysis_service().get_task(task_id)
    if not context:
        return ApiResponse(
            success=False,
            error=ToolError(code="NOT_FOUND", message="任务不存在"),
            meta=_meta(),
        )
    return ApiResponse(success=True, data=context.model_dump(), meta=_meta())


@app.get("/analysis/tasks/{task_id}/logs")
def get_task_logs(task_id: str) -> ApiResponse:
    logs = get_analysis_service().get_logs(task_id)
    return ApiResponse(
        success=True,
        data=[log.model_dump() for log in logs],
        meta=_meta(),
    )


@app.get("/reports/{task_id}")
def get_report(task_id: str) -> ApiResponse:
    context = get_analysis_service().get_task(task_id)
    if not context or not context.report_result:
        return ApiResponse(
            success=False,
            error=ToolError(code="NOT_FOUND", message="报告不存在"),
            meta=_meta(),
        )
    return ApiResponse(success=True, data=context.report_result.model_dump(), meta=_meta())


demo_dir = __import__("pathlib").Path(__file__).resolve().parents[2] / "backend" / "static"
if demo_dir.exists():
    app.mount("/demo", StaticFiles(directory=str(demo_dir), html=True), name="demo")
