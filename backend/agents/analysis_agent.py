"""Analysis agent - executes tools based on structured plan."""

from __future__ import annotations

import time
from typing import Any

from backend.models.schemas import (
    AnalysisOutput,
    DatasetProfile,
    ExecutionLogEntry,
    UnderstandingOutput,
)
from backend.tools.registry import get_tool_registry


class AnalysisAgent:
    def run(
        self,
        plan: UnderstandingOutput,
        dataset: DatasetProfile,
        task_id: str,
        log_callback: Any | None = None,
    ) -> tuple[AnalysisOutput, list[str]]:
        registry = get_tool_registry()
        chart_paths: list[str] = []

        inspect_input = {"dataset_id": dataset.dataset_id}
        inspect_resp = registry.execute(
            "inspect_schema",
            task_id,
            inspect_input,
        )
        if log_callback:
            log_callback(inspect_resp, "inspect_schema", inspect_input)

        analysis_input = {
            "dataset_id": dataset.dataset_id,
            "metrics": plan.metrics,
            "dimensions": plan.dimensions,
            "filters": plan.filters,
            "aggregations": ["sum"],
        }
        analysis_resp = registry.execute("run_analysis", task_id, analysis_input)
        if not analysis_resp.success or not analysis_resp.data:
            raise RuntimeError(
                analysis_resp.error.message if analysis_resp.error else "Analysis failed"
            )
        if log_callback:
            log_callback(analysis_resp, "run_analysis", analysis_input)

        rows = analysis_resp.data.get("rows") or analysis_resp.data.get("result_table") or []
        totals = analysis_resp.data.get("totals") or analysis_resp.data.get("summary") or {}

        anomalies: list[dict[str, Any]] = []
        if plan.intent in {"anomaly_analysis", "trend_analysis"} or any(
            "异常" in step for step in plan.analysis_plan
        ):
            dim = plan.dimensions[0] if plan.dimensions else None
            metric = plan.metrics[0] if plan.metrics else None
            anomaly_input = {
                "rows": rows,
                "metric": metric,
                "dimension": dim,
                "method": "mom_threshold",
                "threshold": 0.2,
            }
            anomaly_resp = registry.execute(
                "detect_anomalies",
                task_id,
                anomaly_input,
            )
            if anomaly_resp.success and anomaly_resp.data:
                anomalies = anomaly_resp.data.get("anomalies", [])
            if log_callback:
                log_callback(anomaly_resp, "detect_anomalies", anomaly_input)

        chart_specs: list[dict[str, Any]] = []
        if rows and plan.dimensions and plan.metrics:
            x_field = plan.dimensions[0]
            y_field = plan.metrics[0]
            if y_field not in rows[0]:
                for key in rows[0]:
                    if plan.metrics[0] in key or key.endswith(plan.metrics[0]):
                        y_field = key
                        break

            intent_titles = {
                "trend_analysis": "趋势分析",
                "compare_analysis": "对比分析",
                "ratio_analysis": "占比分析",
                "anomaly_analysis": "异常分析",
            }
            chart_title = f"{intent_titles.get(plan.intent, '数据分析')} - {y_field}"
            chart_input = {
                "chart_type": plan.chart_type,
                "title": chart_title,
                "data": rows,
                "x_field": x_field,
                "y_field": y_field,
            }
            chart_resp = registry.execute(
                "build_chart",
                task_id,
                chart_input,
            )
            if chart_resp.success and chart_resp.data:
                chart_paths.append(chart_resp.data["chart_path"])
                chart_specs.append(chart_resp.data.get("chart_spec", {}))
            if log_callback:
                log_callback(chart_resp, "build_chart", chart_input)

        output = AnalysisOutput(
            summary_metrics=totals,
            tables=[{"name": "analysis_result", "rows": rows}],
            anomalies=anomalies,
            chart_specs=chart_specs,
        )
        return output, chart_paths


analysis_agent = AnalysisAgent()
