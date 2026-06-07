"""Report generation agent."""

from __future__ import annotations

import logging

from backend.config.llm_settings import load_llm_config
from backend.llm.llm_service import get_llm_service
from backend.models.schemas import AnalysisOutput, ReportOutput, UnderstandingOutput
from backend.tools.registry import get_tool_registry

logger = logging.getLogger(__name__)


def _template_report(
    question: str,
    plan: UnderstandingOutput,
    analysis: AnalysisOutput,
) -> ReportOutput:
    rows = analysis.tables[0]["rows"] if analysis.tables else []
    intent_labels = {
        "trend_analysis": "趋势分析",
        "compare_analysis": "对比分析",
        "ratio_analysis": "占比分析",
        "anomaly_analysis": "异常分析",
    }
    headline = f"{intent_labels.get(plan.intent, '数据')}已完成"
    highlights: list[str] = []
    recommendations: list[str] = []

    if analysis.summary_metrics:
        for key, val in list(analysis.summary_metrics.items())[:3]:
            highlights.append(f"{key}: {val}")

    if rows and plan.dimensions and plan.metrics:
        dim = plan.dimensions[0]
        metric = plan.metrics[0]
        metric_key = metric
        if rows and metric not in rows[0]:
            for k in rows[0]:
                if metric in k:
                    metric_key = k
                    break
        sorted_rows = sorted(
            rows, key=lambda r: float(r.get(metric_key, 0) or 0), reverse=True
        )
        top = sorted_rows[0]
        highlights.append(
            f"{dim}={top.get(dim)} 的 {metric_key} 最高，值为 {top.get(metric_key)}"
        )

    for anomaly in analysis.anomalies[:3]:
        highlights.append(f"异常点 {anomaly.get('point')}: {anomaly.get('reason')}")
        recommendations.append(f"优先排查 {anomaly.get('point')} 相关业务变化")

    if not recommendations and highlights:
        recommendations.append("持续关注关键指标变化并定期复盘")

    registry = get_tool_registry()
    report_resp = registry.execute(
        "generate_report",
        "report",
        {
            "title": "DataIntel 分析报告",
            "question": question,
            "headline": headline,
            "highlights": highlights,
            "recommendations": recommendations,
            "analysis_result": {
                "summary_metrics": analysis.summary_metrics,
                "tables": analysis.tables,
                "table_result": rows,
            },
            "anomaly_result": {"anomalies": analysis.anomalies},
        },
    )
    content = report_resp.data.get("report_markdown", "") if report_resp.data else ""

    return ReportOutput(
        headline=headline,
        highlights=highlights,
        recommendations=recommendations,
        report_markdown=content,
    )


class ReportAgent:
    def run(
        self,
        question: str,
        plan: UnderstandingOutput,
        analysis: AnalysisOutput,
        task_id: str,
        llm_model: str | None = None,
    ) -> ReportOutput:
        config = load_llm_config()
        if config.is_available:
            try:
                return self._llm_report(question, plan, analysis, task_id, llm_model)
            except Exception as exc:
                logger.warning("LLM report failed, fallback to template: %s", exc)
        return _template_report(question, plan, analysis)

    def _llm_report(
        self,
        question: str,
        plan: UnderstandingOutput,
        analysis: AnalysisOutput,
        task_id: str,
        llm_model: str | None,
    ) -> ReportOutput:
        llm = get_llm_service()
        config = load_llm_config()
        template = llm.load_prompt("report_agent")
        user_prompt = llm.render_prompt(
            template,
            {
                "user_question": question,
                "analysis_plan": plan.model_dump(),
                "analysis_result": analysis.model_dump(),
                "chart_specs": analysis.chart_specs,
                "anomalies": analysis.anomalies,
            },
        )
        system = (
            "你是报告生成 Agent，基于结构化事实生成 JSON。"
            "输出字段: headline, highlights, recommendations, report_markdown。"
            "report_markdown 控制在 800 字以内，不得虚构数值。"
        )
        model = llm_model or config.model_report or config.model_default
        temp = config.temperature_report or config.temperature_default
        raw = llm.chat_sync(
            system, user_prompt, model=model, temperature=temp, json_mode=True
        )
        data = llm.extract_json(raw)
        report = ReportOutput.model_validate(data)

        registry = get_tool_registry()
        registry.execute(
            "generate_report",
            task_id,
            {
                "title": "DataIntel 分析报告",
                "question": question,
                "headline": report.headline,
                "highlights": report.highlights,
                "recommendations": report.recommendations,
                "analysis_result": analysis.model_dump(),
                "anomaly_result": {"anomalies": analysis.anomalies},
            },
        )
        return report


report_agent = ReportAgent()
