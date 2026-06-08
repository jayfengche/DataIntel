"""DataIntel Streamlit demo UI."""

from __future__ import annotations

import html
import sys
from pathlib import Path

import backend.bootstrap  # noqa: F401
from backend.bootstrap import ensure_fresh_modules

ensure_fresh_modules()

import pandas as pd
import requests
import streamlit as st

from backend.services.analysis_service import get_analysis_service, get_dataset_service
from backend.services.prompt_routing import should_route_to_general_chat
from backend.services.session_service import get_session_service
from backend.ui.analysis_progress import StreamlitProgressRenderer, render_trace_timeline

ROOT = Path(__file__).resolve().parents[2]
UI_DIR = Path(__file__).resolve().parent
THEME_CSS = UI_DIR / "theme.css"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

API_BASE = "http://127.0.0.1:8000"
AVAILABLE_LLM_MODELS: tuple[str, ...] = (
    "qwen3.6-plus-2026-04-02-plus",
    "qwen3.7-plus",
    "qwen-plus-2025-07-28",
)


def api_post(path: str, **kwargs):
    return requests.post(f"{API_BASE}{path}", timeout=120, **kwargs)


def api_get(path: str):
    return requests.get(f"{API_BASE}{path}", timeout=60)


def llm_status_local() -> dict:
    from backend.config.llm_settings import load_llm_config

    cfg = load_llm_config()
    return {
        "available": cfg.is_available,
        "model": cfg.model_default,
        "base_url": cfg.base_url,
    }


def get_llm_status(use_api: bool) -> dict:
    if use_api:
        try:
            resp = api_get("/llm/status")
            resp.raise_for_status()
            return resp.json().get("data") or {}
        except Exception:
            return {}
    try:
        return llm_status_local()
    except Exception:
        return {}


def get_sidebar_model_options(use_api: bool) -> list[str]:
    return list(AVAILABLE_LLM_MODELS)


def get_default_sidebar_model(use_api: bool, model_options: list[str]) -> str | None:
    default_model = get_llm_status(use_api).get("model") or get_llm_status(use_api).get("model_default")
    if default_model in model_options:
        return default_model
    return None


def ensure_sidebar_model_selection(use_api: bool) -> str | None:
    model_options = get_sidebar_model_options(use_api)
    selected_model = st.session_state.get("selected_llm_model")
    if selected_model in model_options:
        return selected_model
    selected_model = get_default_sidebar_model(use_api, model_options)
    st.session_state.selected_llm_model = selected_model
    st.session_state.selected_llm_model_widget = selected_model
    return selected_model


def ensure_session() -> str:
    if "session_id" not in st.session_state or not st.session_state.session_id:
        if st.session_state.get("use_api"):
            resp = api_post("/sessions")
            resp.raise_for_status()
            st.session_state.session_id = resp.json()["data"]["session_id"]
        else:
            from backend.storage.database import get_storage

            st.session_state.session_id = get_storage().create_session().session_id
        st.session_state.dataset_id = None
        st.session_state.task_id = None
        st.session_state.task_result = None
    return st.session_state.session_id


def hydrate_session_dataset(session_id: str) -> None:
    """Restore active dataset into session_state when Streamlit state was cleared."""
    if st.session_state.get("dataset_id") and st.session_state.get("dataset_profile"):
        return
    if st.session_state.get("dataset_profile") and not st.session_state.get("dataset_id"):
        st.session_state.dataset_id = st.session_state["dataset_profile"].get("dataset_id")
        return
    if st.session_state.get("use_api"):
        return
    from backend.storage.database import get_storage

    session = get_storage().get_session(session_id)
    if not session or not session.active_dataset_id:
        return
    dataset_info = get_storage().get_dataset(session.active_dataset_id)
    if not dataset_info:
        return
    profile, _ = dataset_info
    st.session_state.dataset_id = profile.dataset_id
    st.session_state.dataset_profile = profile.model_dump()


def has_active_dataset() -> bool:
    return bool(st.session_state.get("dataset_id") or st.session_state.get("dataset_profile"))


def active_dataset_id() -> str | None:
    dataset_id = st.session_state.get("dataset_id")
    if dataset_id:
        return dataset_id
    profile = st.session_state.get("dataset_profile")
    if profile:
        return profile.get("dataset_id")
    return None


def run_local_pipeline(
    session_id: str,
    question: str,
    dataset_id: str,
    prior_question: str | None = None,
    llm_model: str | None = None,
    progress_callback=None,
):
    from backend.services.analysis_service import get_analysis_service

    context = get_analysis_service().create_task(
        session_id,
        question,
        dataset_id,
        run=True,
        prior_question=prior_question,
        llm_model=llm_model,
        progress_callback=progress_callback,
    )
    return context.model_dump()


def run_general_chat_local(
    session_id: str,
    question: str,
    llm_model: str | None = None,
) -> dict:
    from backend.llm.llm_service import get_llm_service
    from backend.memory.session_memory import build_conversation_summary
    from backend.models.schemas import ConversationTurn
    from backend.storage.database import get_storage

    prompt = question.strip()
    if not prompt:
        raise ValueError("问题不能为空")
    if llm_model is not None and llm_model not in AVAILABLE_LLM_MODELS:
        raise ValueError(f"不支持的模型: {llm_model}")

    summary = build_conversation_summary(session_id)
    user_prompt = prompt if not summary else f"会话上下文：\n{summary}\n\n当前问题：{prompt}"
    answer = get_llm_service().chat_sync(
        "你是 DataIntel 的通用 AI 助手。未上传数据时直接回答问题，中文优先，保持准确简洁。",
        user_prompt,
        model=llm_model,
    )
    storage = get_storage()
    turn = ConversationTurn(
        session_id=session_id,
        user_message=prompt,
        system_response=answer,
    )
    storage.add_turn(turn)

    session = storage.get_session(session_id)
    if session:
        session.latest_summary = (answer or "").strip()[:80]
        storage.update_session(session)
    return turn.model_dump()


def fetch_session_turns(session_id: str, use_api: bool) -> list[dict]:
    if use_api:
        resp = api_get(f"/sessions/{session_id}/turns")
        return resp.json().get("data", [])
    from backend.storage.database import get_storage

    return [turn.model_dump() for turn in get_storage().get_turns(session_id)]


def resume_clarification_local(
    task_id: str,
    answer: str,
    *,
    progress_callback=None,
):
    from backend.services.analysis_service import get_analysis_service

    context = get_analysis_service().resume_after_clarification(
        task_id,
        answer,
        progress_callback=progress_callback,
    )
    return context.model_dump()


def format_session_label(session: dict, current_id: str | None = None, *, compact: bool = False) -> str:
    sid = session.get("session_id", "")
    short_id = sid.split("_")[-1][-8:] if sid else "unknown"
    updated = session.get("updated_at", "")[:16].replace("T", " ")
    summary = (session.get("latest_summary") or "").strip()
    summary = summary[:18] if compact else summary[:30]
    if sid == current_id:
        return f"● {summary} | {updated} | {short_id}"
    return f"{summary} | {updated} | {short_id}"


def list_sessions_local(limit: int = 50) -> list[dict]:
    return get_session_service().list_sessions(limit=limit)


def apply_workspace_to_state(workspace: dict) -> None:
    session = workspace.get("session") or {}
    st.session_state.session_id = session.get("session_id")
    st.session_state.dataset_id = session.get("active_dataset_id")
    st.session_state.dataset_profile = workspace.get("dataset_profile")
    latest_task = workspace.get("latest_task")
    st.session_state.task_result = latest_task
    st.session_state.task_id = latest_task.get("task_id") if latest_task else None
    if latest_task and latest_task.get("status") == "completed":
        st.session_state.prior_question = latest_task.get("user_question")
    else:
        st.session_state.prior_question = None


def switch_to_session(session_id: str, use_api: bool) -> None:
    if use_api:
        resp = api_post(f"/sessions/{session_id}/activate")
        data = resp.json()
        if not data.get("success"):
            raise RuntimeError(data.get("error", {}).get("message", "切换失败"))
        apply_workspace_to_state(data["data"])
    else:
        workspace = get_session_service().load_workspace(session_id)
        apply_workspace_to_state(workspace)


def fetch_session_tasks(session_id: str, use_api: bool) -> list[dict]:
    if use_api:
        resp = api_get(f"/sessions/{session_id}/tasks?limit=50")
        return resp.json().get("data", [])
    return get_session_service().list_tasks(session_id)


def load_task_into_state(task_id: str, use_api: bool) -> None:
    if use_api:
        resp = api_get(f"/analysis/tasks/{task_id}")
        data = resp.json()
        if not data.get("success"):
            raise RuntimeError(data.get("error", {}).get("message", "任务不存在"))
        task = data["data"]
    else:
        task = get_session_service().get_task_detail(task_id)
    st.session_state.task_result = task
    st.session_state.task_id = task.get("task_id")
    if task.get("status") == "completed":
        st.session_state.prior_question = task.get("user_question")


def inject_theme() -> None:
    if THEME_CSS.exists():
        css = THEME_CSS.read_text(encoding="utf-8")
        st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)


def render_section_header(number: str, title: str) -> None:
    st.markdown(
        f"""
        <div class="di-section-header">
            <span class="di-section-badge">{number}</span>
            <span class="di-section-title">{title}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_sidebar_heading(title: str, *, compact: bool = False) -> None:
    css_class = "di-sidebar-heading-compact" if compact else "di-sidebar-heading"
    st.sidebar.markdown(f'<div class="{css_class}">{title}</div>', unsafe_allow_html=True)


def render_sidebar_top(
    history: list[dict],
    session_tasks: list[dict],
    current_id: str | None,
    use_api: bool,
) -> None:
    # Logo at the very top, full width
    st.sidebar.markdown(
        """
        <div class="di-brand-compact" style="padding-bottom:0.5rem; justify-content:flex-start;">
            <span class="di-brand-compact-cn">智能数据分析</span>
            <span class="di-brand-compact-en">DataIntel</span>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # New session button below logo
    if st.sidebar.button("新会话", key="new_session_compact", help="创建新会话", width="stretch"):
        for key in [
            "session_id",
            "dataset_id",
            "task_id",
            "task_result",
            "dataset_profile",
            "prior_question",
            "analysis_trace",
        ]:
            st.session_state.pop(key, None)
        st.rerun()

    hist_n = len(history)
    task_n = len(session_tasks)
    expander_label = f"会话记录 · 历史{hist_n} / 本会话{task_n}"
    with st.sidebar.expander(expander_label, expanded=False):
        tab_hist, tab_tasks = st.tabs(["历史会话", "本会话"])
        with tab_hist:
            render_sidebar_history_sessions(history, current_id, use_api)
        with tab_tasks:
            render_sidebar_session_tasks(session_tasks, use_api)


def render_sidebar_brand() -> None:
    """Backward-compatible alias."""
    pass


def render_sidebar_config(*, ui=st.sidebar) -> None:
    ui.checkbox(
        "通过 FastAPI 调用（需先启动 uvicorn）",
        key="use_api",
    )


def run_analysis_task(
    session_id: str,
    question: str,
    dataset_id: str,
    prior: str | None,
    use_api: bool,
    llm_model: str | None = None,
    *,
    show_success: bool = True,
    progress_callback=None,
) -> bool:
    if use_api:
        resp = api_post(
            "/analysis/tasks",
            json={
                "session_id": session_id,
                "dataset_id": dataset_id,
                "question": question,
                "run": True,
                "prior_question": prior,
                "llm_model": llm_model,
            },
        )
        result = resp.json()
        if not result.get("success"):
            st.error(result.get("error", {}).get("message", "任务失败"))
            return False
        st.session_state.task_result = result["data"]
        st.session_state.task_id = result["data"]["task_id"]
        if result["data"].get("status") == "completed":
            st.session_state.prior_question = question
    else:
        result = run_local_pipeline(
            session_id,
            question,
            dataset_id,
            prior,
            llm_model=llm_model,
            progress_callback=progress_callback,
        )
        st.session_state.task_result = result
        st.session_state.task_id = result["task_id"]
        if result.get("status") == "completed":
            st.session_state.prior_question = question
    if show_success:
        st.success("任务已提交")
    return True


def run_general_chat_task(
    session_id: str,
    question: str,
    use_api: bool,
    llm_model: str | None = None,
) -> bool:
    if use_api:
        resp = api_post(
            "/chat/ask",
            json={
                "session_id": session_id,
                "question": question,
                "llm_model": llm_model,
            },
        )
        result = resp.json()
        if not result.get("success"):
            st.error(result.get("error", {}).get("message", "问答失败"))
            return False
    else:
        run_general_chat_local(session_id, question, llm_model=llm_model)
    current_task = st.session_state.get("task_result") or {}
    st.session_state.pop("analysis_trace", None)
    if current_task.get("status") == "failed":
        st.session_state.task_result = None
        st.session_state.task_id = None
        st.session_state.prior_question = None
    return True


def render_analysis_banner(question: str, state: str, *, slot=None) -> None:
    titles = {
        "running": "AI 正在分析",
        "complete": "AI 分析完成",
        "error": "AI 分析失败",
        "warning": "AI 需要补充信息",
    }
    preview = html.escape(question if len(question) <= 80 else f"{question[:80]}…")
    title = titles.get(state, titles["running"])
    html_block = f"""
        <div class="di-analyzing-banner di-analyzing-banner--{state}">
            <div class="di-analyzing-title">{title}</div>
            <div class="di-analyzing-subtitle">问题：{preview}</div>
        </div>
        """
    target = slot if slot is not None else st
    target.markdown(html_block, unsafe_allow_html=True)


def run_analysis_with_progress(
    session_id: str,
    question: str,
    dataset_id: str,
    prior: str | None,
    use_api: bool,
    llm_model: str | None = None,
    *,
    ui=None,
) -> bool:
    ui = ui or st
    banner_slot = ui.empty()
    render_analysis_banner(question, "running", slot=banner_slot)
    progress = ui.progress(0, text="准备启动分析…")
    renderer = StreamlitProgressRenderer(progress, estimated_steps=12, ui=ui)

    with ui.status("分析过程（实时）", expanded=True) as status:
        ui.caption("理解问题 → 工具调用 → 分析结果 → 报告生成")
        try:
            if use_api:
                ui.info("FastAPI 模式下暂不支持逐步展示，完成后可在主区「执行日志」查看。")
                ok = run_analysis_task(
                    session_id,
                    question,
                    dataset_id,
                    prior,
                    use_api,
                    llm_model,
                    show_success=False,
                )
            else:
                ok = run_analysis_task(
                    session_id,
                    question,
                    dataset_id,
                    prior,
                    use_api,
                    llm_model,
                    show_success=False,
                    progress_callback=renderer.as_callback(),
                )
            if ok:
                task = st.session_state.get("task_result") or {}
                task_status = task.get("status", "")
                if task_status == "need_clarification":
                    banner_state = "warning"
                    label = "等待补充信息"
                    trace_status = "warning"
                else:
                    banner_state = "complete"
                    label = "分析完成"
                    trace_status = "complete"
                renderer.complete(success=True, label=label)
                status.update(label=label, state="complete", expanded=False)
            else:
                banner_state = "error"
                trace_status = "error"
                renderer.complete(success=False, label="分析未完成")
                status.update(label="分析未完成", state="error", expanded=True)
        except Exception:
            banner_state = "error"
            trace_status = "error"
            renderer.complete(success=False, label="分析失败")
            status.update(label="分析失败", state="error", expanded=True)
            st.session_state.analysis_trace = renderer.export_trace(question, status="error")
            render_analysis_banner(question, "error", slot=banner_slot)
            raise

    st.session_state.analysis_trace = renderer.export_trace(question, status=trace_status)
    render_analysis_banner(question, banner_state, slot=banner_slot)
    return ok


def run_clarification_with_progress(
    session_id: str,
    task_id: str,
    answer: str,
    use_api: bool,
    *,
    ui=None,
) -> bool:
    ui = ui or st
    task = st.session_state.get("task_result") or {}
    base_question = task.get("user_question", "")
    preview = f"{base_question}\n补充: {answer}" if base_question else answer

    banner_slot = ui.empty()
    render_analysis_banner(preview, "running", slot=banner_slot)
    progress = ui.progress(0, text="正在根据补充说明继续分析…")
    renderer = StreamlitProgressRenderer(progress, estimated_steps=12, ui=ui)

    with ui.status("分析过程（实时）", expanded=True) as status:
        ui.caption("已收到补充说明，正在重新理解问题并继续分析…")
        try:
            if use_api:
                ui.info("FastAPI 模式下暂不支持逐步展示，完成后可在主区「执行日志」查看。")
                resp = api_post(
                    "/analysis/tasks/clarify",
                    json={"task_id": task_id, "clarification_answer": answer},
                )
                result = resp.json()
                if not result.get("success"):
                    ui.error(result.get("error", {}).get("message", "失败"))
                    ok = False
                else:
                    st.session_state.task_result = result["data"]
                    st.session_state.task_id = result["data"]["task_id"]
                    ok = True
            else:
                result = resume_clarification_local(
                    task_id,
                    answer,
                    progress_callback=renderer.as_callback(),
                )
                st.session_state.task_result = result
                st.session_state.task_id = result["task_id"]
                ok = True

            if ok:
                task = st.session_state.get("task_result") or {}
                task_status = task.get("status", "")
                merged_question = task.get("user_question", preview)
                if task_status == "need_clarification":
                    banner_state = "warning"
                    label = "仍需补充信息"
                    trace_status = "warning"
                elif task_status == "completed":
                    banner_state = "complete"
                    label = "分析完成"
                    trace_status = "complete"
                    st.session_state.prior_question = merged_question
                else:
                    banner_state = "error"
                    label = "分析未完成"
                    trace_status = "error"
                renderer.complete(success=banner_state != "error", label=label)
                status.update(label=label, state="complete", expanded=False)
            else:
                banner_state = "error"
                trace_status = "error"
                merged_question = preview
                renderer.complete(success=False, label="分析未完成")
                status.update(label="分析未完成", state="error", expanded=True)
        except Exception:
            banner_state = "error"
            trace_status = "error"
            merged_question = preview
            renderer.complete(success=False, label="分析失败")
            status.update(label="分析失败", state="error", expanded=True)
            st.session_state.analysis_trace = renderer.export_trace(
                merged_question, status="error"
            )
            render_analysis_banner(preview, "error", slot=banner_slot)
            raise

    st.session_state.analysis_trace = renderer.export_trace(
        merged_question, status=trace_status
    )
    render_analysis_banner(merged_question, banner_state, slot=banner_slot)
    return ok


def render_sidebar_history_sessions(
    history: list[dict],
    current_id: str | None,
    use_api: bool,
    *,
    ui=st,
) -> None:
    if not history:
        ui.caption("暂无已完成分析的历史会话")
        return
    if current_id not in {item["session_id"] for item in history}:
        ui.caption("当前为新会话，完成分析后会出现在此列表。")
    for item in history:
        sid = item["session_id"]
        label = format_session_label(item, current_id=current_id, compact=True)
        if sid == current_id:
            ui.button(label, key=f"sess_{sid}", type="primary", disabled=True)
        elif ui.button(label, key=f"sess_{sid}"):
            try:
                switch_to_session(sid, use_api)
                st.rerun()
            except Exception as exc:
                st.sidebar.error(str(exc))


def render_sidebar_session_tasks(session_tasks: list[dict], use_api: bool, *, ui=st) -> None:
    if not session_tasks:
        ui.caption("当前会话还没有提问记录")
        return
    for idx, item in enumerate(reversed(session_tasks), start=1):
        q = item.get("user_question", "")
        preview = q.replace("\n", " ")[:36]
        status = item.get("status", "")
        label = f"{len(session_tasks) - idx + 1}. [{status}] {preview}"
        if ui.button(label, key=f"hist_task_{item['task_id']}"):
            try:
                load_task_into_state(item["task_id"], use_api)
                st.rerun()
            except Exception as exc:
                st.sidebar.error(str(exc))


def render_agent_chat_history(session_tasks: list[dict], *, ui=st) -> None:
    session_id = st.session_state.get("session_id")
    use_api = st.session_state.get("use_api", False)
    turns = fetch_session_turns(session_id, use_api) if session_id else []
    general_turns = [turn for turn in turns if not turn.get("task_id")]

    if not session_tasks and not turns:
        ui.caption("直接提问，或上传数据后做分析。")
        return
    if not session_tasks:
        for turn in turns[-8:]:
            with ui.chat_message("user"):
                ui.markdown((turn.get("user_message") or "（空问题）")[:400])
            with ui.chat_message("assistant"):
                ui.markdown((turn.get("system_response") or "（空回复）")[:400])
        return

    shown = list(reversed(session_tasks[-8:]))
    for item in shown:
        q = item.get("user_question", "")
        display_q = q.split("\n\n追问/补充:")[0].strip() if "追问/补充:" in q else q.strip()
        with ui.chat_message("user"):
            ui.markdown(display_q[:400] or "（空问题）")

        status = item.get("status", "")
        if status == "completed":
            report = item.get("report_result") or {}
            text = report.get("headline") or "分析完成，请查看右侧结果。"
            with ui.chat_message("assistant"):
                ui.markdown(text[:400])
        elif status == "need_clarification":
            cq = (item.get("plan") or {}).get("clarification_question", "需要补充信息")
            with ui.chat_message("assistant"):
                ui.markdown(f"**需要补充：** {cq}")
        elif status == "failed":
            with ui.chat_message("assistant"):
                ui.markdown(f"分析失败：{item.get('error_message', '未知错误')}")

    if general_turns:
        ui.caption("普通问答")
        for turn in general_turns[-6:]:
            with ui.chat_message("user"):
                ui.markdown((turn.get("user_message") or "（空问题）")[:400])
            with ui.chat_message("assistant"):
                ui.markdown((turn.get("system_response") or "（空回复）")[:400])


def render_sidebar_analysis_progress(session_id: str, use_api: bool, *, ui=st) -> None:
    pending_clarify = st.session_state.pop("pending_clarification", None)
    if pending_clarify:
        try:
            run_clarification_with_progress(
                session_id,
                pending_clarify["task_id"],
                pending_clarify["answer"],
                use_api,
                ui=ui,
            )
        except Exception as exc:
            ui.error(str(exc))
        return

    pending_chat = st.session_state.pop("pending_general_chat", None)
    if pending_chat:
        pending_slot = ui.empty()
        pending_slot.info("LLM 正在回答…")
        try:
            ok = run_general_chat_task(
                session_id,
                pending_chat["question"],
                use_api,
                pending_chat.get("llm_model"),
            )
            pending_slot.empty()
            if ok:
                st.rerun()
        except Exception as exc:
            pending_slot.empty()
            ui.error(str(exc))
        return

    pending = st.session_state.pop("pending_analysis", None)
    if pending:
        try:
            run_analysis_with_progress(
                session_id,
                pending["question"],
                pending["dataset_id"],
                pending.get("prior_question"),
                use_api,
                pending.get("llm_model"),
                ui=ui,
            )
        except Exception as exc:
            ui.error(str(exc))
        return

    trace = st.session_state.get("analysis_trace")
    if not trace:
        return

    state = trace.get("status", "complete")
    render_analysis_banner(trace.get("question", ""), state, slot=ui)
    label = {
        "complete": "分析完成",
        "error": "分析失败",
        "warning": "等待补充信息",
    }.get(state, "分析完成")
    ui.progress(100, text=label)
    with ui.expander("分析过程记录", expanded=state == "running"):
        render_trace_timeline(trace.get("events", []), ui=ui)


def render_sidebar_model_selector(use_api: bool, *, ui=st) -> None:
    model_options = get_sidebar_model_options(use_api)
    current_model = ensure_sidebar_model_selection(use_api)
    widget_value = st.session_state.get("selected_llm_model_widget")
    if widget_value not in model_options:
        st.session_state.selected_llm_model_widget = current_model or model_options[0]
    ui.selectbox(
        "选择分析模型",
        options=model_options,
        key="selected_llm_model_widget",
        label_visibility="collapsed",
        help="新提交的问题使用当前模型；补充说明会沿用原任务模型。",
        placeholder="跟随系统默认模型",
    )
    selected_model = st.session_state.get("selected_llm_model_widget")
    if selected_model in model_options:
        st.session_state.selected_llm_model = selected_model


def render_sidebar_agent_input(session_id: str, use_api: bool, *, ui=st) -> None:
    task = st.session_state.get("task_result") or {}
    dataset_id = active_dataset_id()

    if task.get("status") == "need_clarification":
        cq = (task.get("plan") or {}).get("clarification_question", "需要补充信息")
        ui.markdown(
            f'<div class="di-agent-hint">{html.escape(cq)}</div>',
            unsafe_allow_html=True,
        )
        prompt = ui.chat_input("补充说明，Enter 发送", key="agent_clarify_input")
        if prompt and prompt.strip():
            st.session_state.pending_clarification = {
                "task_id": task["task_id"],
                "answer": prompt.strip(),
            }
            st.rerun()
        return

    prompt = ui.chat_input("输入分析问题，Enter 发送", key="agent_question_input")
    if prompt and prompt.strip():
        if should_route_to_general_chat(
            prompt.strip(),
            has_dataset=bool(has_active_dataset() and dataset_id),
        ):
            st.session_state.pending_general_chat = {
                "question": prompt.strip(),
                "llm_model": st.session_state.get("selected_llm_model"),
            }
            st.rerun()
            return
        st.session_state.pending_analysis = {
            "question": prompt.strip(),
            "dataset_id": dataset_id,
            "prior_question": st.session_state.get("prior_question"),
            "llm_model": st.session_state.get("selected_llm_model"),
        }
        st.rerun()


def render_sidebar_agent_panel(session_id: str, use_api: bool, session_tasks: list[dict]) -> None:
    # 中间区域自动撑开，内部滚动
    with st.sidebar.container(border=False):
        st.markdown('<div class="di-sidebar-panel-marker"></div>', unsafe_allow_html=True)
        render_agent_chat_history(session_tasks, ui=st)
        render_sidebar_analysis_progress(session_id, use_api, ui=st)


def render_sidebar_agent_footer(session_id: str, use_api: bool) -> None:
    with st.sidebar.container(border=False):
        st.markdown('<div class="di-sidebar-footer-spacer"></div>', unsafe_allow_html=True)
        render_sidebar_agent_input(session_id, use_api, ui=st)
        render_sidebar_model_selector(use_api, ui=st)
        render_sidebar_config(ui=st)


def render_analysis_progress_section(session_id: str, use_api: bool) -> None:
    """Backward-compatible alias — progress now lives in sidebar agent panel."""
    render_sidebar_analysis_progress(session_id, use_api)


def process_pending_analysis(session_id: str, use_api: bool) -> None:
    """Backward-compatible alias."""
    render_analysis_progress_section(session_id, use_api)


st.set_page_config(page_title="DataIntel", page_icon="📊", layout="wide")
inject_theme()

use_api = st.session_state.get("use_api", False)
session_id = ensure_session()
hydrate_session_dataset(session_id)

if not use_api:
    get_session_service().purge_empty_sessions(keep_session_id=session_id)

try:
    if use_api:
        history = api_get("/sessions").json().get("data", [])
        history = [h for h in history if (h.get("latest_summary") or "").strip()]
    else:
        history = get_session_service().list_sessions(with_summary_only=True)
except Exception:
    history = []

session_id = st.session_state.get("session_id") or session_id
session_tasks = fetch_session_tasks(session_id, use_api)

render_sidebar_top(history, session_tasks, st.session_state.get("session_id"), use_api)
render_sidebar_agent_panel(session_id, use_api, session_tasks)

st.markdown('<div class="di-upload-offset"></div>', unsafe_allow_html=True)

with st.container(border=True):
    render_section_header("1", "上传数据")
    uploaded = st.file_uploader("选择 CSV 或 Excel 文件", type=["csv", "xlsx", "xls"])
    if uploaded and st.button("上传数据集", type="primary"):
        try:
            if use_api:
                resp = api_post(
                    f"/datasets/upload?session_id={session_id}",
                    files={"file": (uploaded.name, uploaded.getvalue())},
                )
                data = resp.json()
                if not data.get("success"):
                    st.error(data.get("error", {}).get("message", "上传失败"))
                else:
                    profile = data["data"]
                    st.session_state.dataset_id = profile["dataset_id"]
                    st.session_state.dataset_profile = profile
                    st.session_state.task_id = None
                    st.session_state.task_result = None
                    st.session_state.prior_question = None
                    st.session_state.pop("analysis_trace", None)
                    st.success("数据集已上传")
                    st.rerun()
            else:
                from backend.services.analysis_service import get_dataset_service

                profile = get_dataset_service().upload(
                    session_id, uploaded.name, uploaded.getvalue()
                )
                st.session_state.dataset_id = profile.dataset_id
                st.session_state.dataset_profile = profile.model_dump()
                st.session_state.task_id = None
                st.session_state.task_result = None
                st.session_state.prior_question = None
                st.session_state.pop("analysis_trace", None)
                st.success("数据集已上传")
                st.rerun()
        except Exception as exc:
            st.error(str(exc))

    if st.session_state.get("dataset_profile"):
        profile = st.session_state.dataset_profile
        st.markdown(
            f'<p style="margin:0 0 0.75rem;color:#64748B;font-weight:600;">'
            f'行数: <span style="color:#0F172A;">{profile.get("row_count")}</span> · '
            f'列数: <span style="color:#0F172A;">{profile.get("column_count")}</span></p>',
            unsafe_allow_html=True,
        )
        preview = profile.get("preview_rows") or []
        if preview:
            st.dataframe(pd.DataFrame(preview), width="stretch")

st.divider()

task = st.session_state.get("task_result")
if not task and session_tasks:
    st.info("该会话有历史提问。请在左侧「本会话提问记录」中点击某条记录查看结果。")

if task:
    render_section_header("2", "分析结果")
    status = task.get("status", "")
    if status == "need_clarification":
        cq = task.get("plan", {}).get("clarification_question", "需要补充信息")
        st.info(f"AI 需要补充信息：{cq}（请在左侧对话框输入补充说明并按 Enter）")
    elif status == "failed":
        st.error(task.get("error_message", "任务失败"))

    tabs = st.tabs(["结构化结果", "图表", "报告", "执行日志", "会话历史"])

    with tabs[0]:
        analysis = task.get("analysis_result") or {}
        if analysis.get("summary_metrics"):
            st.json(analysis["summary_metrics"])
        tables = analysis.get("tables") or []
        if tables:
            rows = tables[0].get("rows", [])
            if rows:
                st.dataframe(pd.DataFrame(rows), width="stretch")
        if analysis.get("anomalies"):
            st.subheader("异常点")
            st.json(analysis["anomalies"])

    with tabs[1]:
        for path in task.get("chart_paths") or []:
            p = Path(path)
            if p.exists():
                st.image(str(p), width="stretch")

    with tabs[2]:
        report = task.get("report_result") or {}
        if report.get("report_markdown"):
            st.markdown(report["report_markdown"])
        elif report.get("headline"):
            st.write(report["headline"])

    with tabs[3]:
        task_id = task.get("task_id")
        if task_id:
            if use_api:
                logs_resp = api_get(f"/analysis/tasks/{task_id}/logs")
                logs = logs_resp.json().get("data", [])
            else:
                from backend.services.analysis_service import get_analysis_service

                logs = [l.model_dump() for l in get_analysis_service().get_logs(task_id)]
            if logs:
                st.dataframe(pd.DataFrame(logs), width="stretch")
            else:
                st.info("暂无日志")

    with tabs[4]:
        turns = fetch_session_turns(session_id, use_api)
        if turns:
            for turn in turns:
                st.markdown(f"**用户**: {turn.get('user_message', '')}")
                st.markdown(f"**系统**: {turn.get('system_response', '')}")
                st.divider()
        else:
            st.info("暂无会话历史")

render_sidebar_agent_footer(session_id, use_api)
