"""Chart building and report generation tools."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from backend.config.settings import get_settings
from backend.models.schemas import new_id
from backend.tools.chart_style import configure_matplotlib_fonts

configure_matplotlib_fonts()

DEFAULT_MAX_CHART_ITEMS = 15


def _short_label(value: str, max_len: int = 12) -> str:
    text = str(value)
    if len(text) <= max_len:
        return text
    return text[: max_len - 1] + "…"


def _limit_chart_rows(
    data: list[dict[str, Any]],
    x_field: str,
    y_field: str,
    chart_type: str,
    max_items: int,
) -> tuple[list[dict[str, Any]], bool]:
    if len(data) <= max_items:
        return data, False

    if chart_type == "line":
        return data[-max_items:], True

    sorted_rows = sorted(
        data,
        key=lambda row: float(row.get(y_field, 0) or 0),
        reverse=True,
    )
    limited = sorted_rows[:max_items]

    if chart_type == "pie":
        others = sorted_rows[max_items:]
        others_sum = sum(float(row.get(y_field, 0) or 0) for row in others)
        if others_sum > 0:
            limited = limited + [{x_field: "其他", y_field: others_sum}]

    return limited, True


def build_chart(payload: dict[str, Any], task_id: str) -> dict[str, Any]:
    settings = get_settings()
    chart_type = payload.get("chart_type", "bar")
    title = payload.get("title", "Analysis Chart")
    data = payload.get("data") or []
    x_field = payload.get("x_field")
    y_field = payload.get("y_field")
    max_items = int(payload.get("max_items", DEFAULT_MAX_CHART_ITEMS))

    if not data or not x_field or not y_field:
        raise ValueError("Chart requires data, x_field and y_field")

    total_items = len(data)
    data, truncated = _limit_chart_rows(data, x_field, y_field, chart_type, max_items)
    if truncated:
        title = f"{title}（展示前 {len(data) if chart_type != 'pie' else max_items} 项，共 {total_items} 项）"

    x_vals = [_short_label(row.get(x_field, "")) for row in data]
    y_vals = [float(row.get(y_field, 0) or 0) for row in data]

    fig_width = max(10, min(16, len(x_vals) * 0.75))
    fig, ax = plt.subplots(figsize=(fig_width, 5.5))
    if chart_type == "line":
        ax.plot(x_vals, y_vals, marker="o")
        plt.xticks(rotation=30, ha="right")
    elif chart_type == "pie":
        ax.pie(y_vals, labels=x_vals, autopct="%1.1f%%")
    elif chart_type == "scatter":
        ax.scatter(range(len(y_vals)), y_vals)
        ax.set_xticks(range(len(x_vals)))
        ax.set_xticklabels(x_vals, rotation=30, ha="right")
    else:
        ax.bar(x_vals, y_vals)
        plt.xticks(rotation=30, ha="right")

    ax.set_title(title)
    if chart_type != "pie":
        ax.set_xlabel(x_field)
        ax.set_ylabel(y_field)
    fig.tight_layout()

    chart_id = new_id("chart")
    chart_path = settings.artifacts_dir / f"{chart_id}.png"
    fig.savefig(chart_path, dpi=120)
    plt.close(fig)

    return {
        "chart_id": chart_id,
        "chart_file_path": str(chart_path),
        "chart_path": str(chart_path),
        "chart_config": {
            "type": chart_type,
            "title": title,
            "x": x_field,
            "y": y_field,
            "total_items": total_items,
            "displayed_items": len(data),
            "truncated": truncated,
        },
        "chart_spec": {
            "type": chart_type,
            "x": x_field,
            "y": y_field,
        },
    }


def generate_report(payload: dict[str, Any], task_id: str) -> dict[str, Any]:
    settings = get_settings()
    title = payload.get("title", "数据分析报告")
    question = payload.get("question", "")
    analysis_result = payload.get("analysis_result") or {}
    anomalies = payload.get("anomaly_result") or payload.get("anomalies") or {}
    if isinstance(anomalies, dict):
        anomaly_list = anomalies.get("anomalies", [])
    else:
        anomaly_list = anomalies

    headline = payload.get("headline") or analysis_result.get("headline") or "分析完成"
    highlights = payload.get("highlights") or analysis_result.get("highlights") or []
    recommendations = payload.get("recommendations") or analysis_result.get(
        "recommendations"
    ) or []

    summary_metrics = analysis_result.get("summary_metrics") or analysis_result.get(
        "summary"
    ) or {}

    lines = [
        f"# {title}",
        "",
        "## 问题背景",
        question or "（未提供问题描述）",
        "",
        "## 核心结论",
        f"**{headline}**",
        "",
    ]

    if highlights:
        lines.append("## 关键发现")
        for item in highlights:
            lines.append(f"- {item}")
        lines.append("")

    if summary_metrics:
        lines.append("## 汇总指标")
        for key, val in summary_metrics.items():
            lines.append(f"- **{key}**: {val}")
        lines.append("")

    rows = analysis_result.get("tables") or []
    if rows:
        table = rows[0] if isinstance(rows, list) else rows
        if isinstance(table, dict) and "rows" in table:
            table_rows = table["rows"]
            table_name = table.get("name", "result")
        else:
            table_rows = analysis_result.get("table_result") or analysis_result.get(
                "result_table"
            ) or []
            table_name = "analysis_result"
        if table_rows:
            lines.append("## 数据明细")
            headers = list(table_rows[0].keys())
            lines.append("| " + " | ".join(headers) + " |")
            lines.append("| " + " | ".join(["---"] * len(headers)) + " |")
            for row in table_rows[:20]:
                lines.append(
                    "| "
                    + " | ".join(str(row.get(h, "")) for h in headers)
                    + " |"
                )
            lines.append("")

    if anomaly_list:
        lines.append("## 异常分析")
        for item in anomaly_list:
            reason = item.get("reason", "")
            point = item.get("point", item.get("group", ""))
            lines.append(f"- **{point}**: {reason}")
        lines.append("")

    if recommendations:
        lines.append("## 业务建议")
        for item in recommendations:
            lines.append(f"- {item}")
        lines.append("")

    content = "\n".join(lines)
    report_id = new_id("report")
    report_path = settings.reports_dir / f"{report_id}.md"
    report_path.write_text(content, encoding="utf-8")

    return {
        "report_id": report_id,
        "format": "markdown",
        "content": content,
        "report_markdown": content,
        "report_path": str(report_path),
        "size_bytes": report_path.stat().st_size,
    }
