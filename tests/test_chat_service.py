"""Tests for general chat service."""

from __future__ import annotations

from pathlib import Path

from backend.services.chat_service import ChatService
from backend.storage.database import Storage


class DummyLlm:
    def chat_sync(self, system_prompt: str, user_prompt: str, *, model: str | None = None, temperature=None, json_mode: bool = False) -> str:
        return f"reply via {model or 'default'}"


def test_general_chat_saves_turn_and_updates_session_summary(tmp_path: Path, monkeypatch) -> None:
    storage = Storage(db_path=tmp_path / "chat.db")
    session = storage.create_session()

    monkeypatch.setattr("backend.services.chat_service.get_storage", lambda: storage)
    monkeypatch.setattr("backend.services.chat_service.get_llm_service", lambda: DummyLlm())
    monkeypatch.setattr("backend.memory.session_memory.get_storage", lambda: storage)

    service = ChatService()
    turn = service.ask(session.session_id, "你好", llm_model="qwen3.7-plus")

    assert turn.system_response == "reply via qwen3.7-plus"
    turns = storage.get_turns(session.session_id)
    assert len(turns) == 1
    assert turns[0].user_message == "你好"
    updated = storage.get_session(session.session_id)
    assert updated is not None
    assert updated.latest_summary == "reply via qwen3.7-plus"


def test_general_chat_rejects_unsupported_model(tmp_path: Path, monkeypatch) -> None:
    storage = Storage(db_path=tmp_path / "chat.db")
    session = storage.create_session()

    monkeypatch.setattr("backend.services.chat_service.get_storage", lambda: storage)
    monkeypatch.setattr("backend.services.chat_service.get_llm_service", lambda: DummyLlm())
    monkeypatch.setattr("backend.memory.session_memory.get_storage", lambda: storage)

    service = ChatService()

    try:
        service.ask(session.session_id, "你好", llm_model="bad-model")
    except ValueError as exc:
        assert str(exc) == "不支持的模型: bad-model"
    else:
        raise AssertionError("expected invalid model to be rejected")