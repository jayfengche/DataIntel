"""Session memory helpers for multi-turn follow-up."""

from __future__ import annotations

from backend.models.schemas import ConversationTurn, SessionSnapshot
from backend.storage.database import get_storage


def build_conversation_summary(session_id: str, max_turns: int = 3) -> str:
    storage = get_storage()
    session = storage.get_session(session_id)
    turns = storage.get_turns(session_id, limit=max_turns)

    parts: list[str] = []
    if session and session.latest_summary:
        parts.append(f"最近一次分析结论: {session.latest_summary}")
    if session and session.latest_task_id:
        parts.append(f"最近任务 ID: {session.latest_task_id}")

    recent = turns[-max_turns:] if turns else []
    for turn in recent:
        parts.append(f"用户: {turn.user_message}")
        parts.append(f"系统: {turn.system_response}")

    return "\n".join(parts) if parts else ""


def merge_follow_up_question(prior_question: str, follow_up: str) -> str:
    prior = prior_question.strip()
    follow = follow_up.strip()
    if not prior:
        return follow
    if not follow:
        return prior
    return f"{prior}\n\n追问/补充: {follow}"


def merge_clarification(original_question: str, clarification: str) -> str:
    return merge_follow_up_question(original_question, clarification)
