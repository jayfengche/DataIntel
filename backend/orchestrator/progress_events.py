"""Structured progress events for orchestrator and UI streaming."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from backend.models.schemas import ToolResponse, UnderstandingOutput

INTENT_LABELS = {
    "trend_analysis": "趋势分析",
    "compare_analysis": "对比分析",
    "ratio_analysis": "占比分析",
    "anomaly_analysis": "异常分析",
}


@dataclass
class ProgressEvent:
    phase: str
    title: str
    message: str
    status: str = "running"
    next_step: str | None = None
    data: dict[str, Any] | None = field(default=None)


def _short_json(value: Any, max_len: int = 160) -> str:
    text = str(value)
    if len(text) <= max_len:
        return text
    return text[: max_len - 1] + "…"


def summarize_tool_input(tool_name: str, tool_input: dict[str, Any] | None) -> str:
    if not tool_input:
        return f"准备调用 `{tool_name}`"
    if tool_name == "run_analysis":
        metrics = tool_input.get("metrics") or []
        dimensions = tool_input.get("dimensions") or []
        return f"指标：{', '.join(metrics) or '—'}；维度：{', '.join(dimensions) or '—'}"
    if tool_name == "build_chart":
        return (
            f"图表类型：{tool_input.get('chart_type', 'bar')}；"
            f"X：{tool_input.get('x_field', '—')}；Y：{tool_input.get('y_field', '—')}"
        )
    if tool_name == "detect_anomalies":
        return (
            f"指标：{tool_input.get('metric', '—')}；"
            f"维度：{tool_input.get('dimension', '—')}；"
            f"方法：{tool_input.get('method', '—')}"
        )
    return _short_json(tool_input)


def summarize_tool_output(resp: ToolResponse) -> str:
    if not resp.success:
        return resp.error.message if resp.error else "工具执行失败"
    data = resp.data or {}
    parts: list[str] = []
    rows = data.get("rows") or data.get("result_table")
    if isinstance(rows, list):
        parts.append(f"返回结果表 {len(rows)} 行")
    if data.get("row_count") is not None:
        parts.append(f"数据行数 {data['row_count']}")
    totals = data.get("totals") or data.get("summary")
    if totals:
        parts.append(f"汇总：{_short_json(totals)}")
    anomalies = data.get("anomalies")
    if isinstance(anomalies, list):
        parts.append(f"识别异常 {len(anomalies)} 条")
    if data.get("chart_path"):
        parts.append("已生成图表文件")
    if data.get("quality_summary"):
        parts.append("完成字段质量检查")
    if data.get("columns"):
        parts.append(f"字段数 {len(data['columns'])}")
    return "；".join(parts) if parts else "执行成功"


def plan_summary(plan: UnderstandingOutput) -> str:
    intent = INTENT_LABELS.get(plan.intent, plan.intent)
    metrics = "、".join(plan.metrics) if plan.metrics else "—"
    dimensions = "、".join(plan.dimensions) if plan.dimensions else "—"
    steps = " → ".join(plan.analysis_plan) if plan.analysis_plan else "—"
    return (
        f"分析类型：{intent}；指标：{metrics}；维度：{dimensions}。"
        f"计划步骤：{steps}"
    )


def tool_progress_event(
    resp: ToolResponse,
    step_name: str,
    tool_input: dict[str, Any] | None = None,
    *,
    next_step: str | None = None,
) -> ProgressEvent:
    status = "success" if resp.success else "error"
    title = f"工具 · {resp.tool_name or step_name}"
    if resp.success:
        message = f"{summarize_tool_input(step_name, tool_input)} → {summarize_tool_output(resp)}"
    else:
        message = summarize_tool_output(resp)
    return ProgressEvent(
        phase="tool",
        title=title,
        message=message,
        status=status,
        next_step=next_step,
        data={
            "tool": resp.tool_name or step_name,
            "input": tool_input or {},
            "output": resp.data or {},
            "duration_ms": resp.duration_ms,
            "success": resp.success,
            "error": resp.error.model_dump() if resp.error else None,
        },
    )
