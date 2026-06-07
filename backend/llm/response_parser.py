"""Normalize LLM JSON output to match UnderstandingOutput schema."""

from __future__ import annotations

from typing import Any


def normalize_understanding(data: dict[str, Any]) -> dict[str, Any]:
    result = dict(data)

    intent = result.get("intent")
    if isinstance(intent, list):
        result["intent"] = intent[0] if intent else "compare_analysis"
    elif intent is None:
        result["intent"] = "compare_analysis"

    for field in ("metrics", "dimensions", "analysis_plan"):
        value = result.get(field)
        if value is None:
            result[field] = []
        elif isinstance(value, str):
            result[field] = [value]

    need = result.get("need_clarification", False)
    if isinstance(need, str):
        result["need_clarification"] = need.lower() in {"true", "1", "yes", "是"}
    result.setdefault("filters", [])
    result.setdefault("chart_type", "bar")

    if result.get("need_clarification") and not result.get("clarification_question"):
        result["clarification_question"] = "请补充分析所需的指标或维度信息。"

    return result
