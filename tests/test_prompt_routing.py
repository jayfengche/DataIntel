"""Tests for prompt routing between analysis and general chat."""

from __future__ import annotations

from backend.services.prompt_routing import should_route_to_general_chat


def test_routes_greeting_to_general_chat_even_with_dataset() -> None:
    assert should_route_to_general_chat("你好", has_dataset=True) is True


def test_routes_general_explanation_question_to_general_chat() -> None:
    assert should_route_to_general_chat("同比增长是什么意思", has_dataset=True) is True


def test_routes_analysis_request_to_analysis_when_dataset_exists() -> None:
    assert should_route_to_general_chat("帮我分析各分公司的完成率", has_dataset=True) is False


def test_routes_everything_to_general_chat_without_dataset() -> None:
    assert should_route_to_general_chat("帮我分析各分公司的完成率", has_dataset=False) is True