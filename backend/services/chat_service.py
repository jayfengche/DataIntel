"""General chat service for sessions without dataset analysis."""

from __future__ import annotations

from backend.llm.llm_service import get_llm_service
from backend.memory.session_memory import build_conversation_summary
from backend.models.schemas import ConversationTurn
from backend.storage.database import get_storage

SUPPORTED_CHAT_MODELS: tuple[str, ...] = (
    "qwen3.6-plus-2026-04-02-plus",
    "qwen3.7-plus",
    "qwen-plus-2025-07-28",
)

GENERAL_CHAT_SYSTEM_PROMPT = (
    "你是 智能数据分析 的通用 AI 助手。"
    "当用户未上传数据时，直接回答问题；"
    "当上下文里有历史问答时，结合上下文保持连续性。"
    "回答保持准确、简洁、中文优先，不虚构不存在的文件或数据。"
)


class ChatService:
    def __init__(self) -> None:
        self.storage = get_storage()
        self.llm = get_llm_service()

    def ask(self, session_id: str, question: str, *, llm_model: str | None = None) -> ConversationTurn:
        prompt = question.strip()
        if not prompt:
            raise ValueError("问题不能为空")
        if llm_model is not None and llm_model not in SUPPORTED_CHAT_MODELS:
            raise ValueError(f"不支持的模型: {llm_model}")

        summary = build_conversation_summary(session_id)
        user_prompt = prompt
        if summary:
            user_prompt = f"会话上下文：\n{summary}\n\n当前问题：{prompt}"

        answer = self.llm.chat_sync(
            GENERAL_CHAT_SYSTEM_PROMPT,
            user_prompt,
            model=llm_model,
        )
        turn = ConversationTurn(
            session_id=session_id,
            user_message=prompt,
            system_response=answer,
        )
        self.storage.add_turn(turn)

        session = self.storage.get_session(session_id)
        if session:
            session.latest_summary = (answer or "").strip()[:80]
            self.storage.update_session(session)
        return turn


_chat_service: ChatService | None = None


def get_chat_service() -> ChatService:
    global _chat_service
    if _chat_service is None:
        _chat_service = ChatService()
    return _chat_service