"""Statistical analysis and anomaly detection tools."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from backend.tools.dataset_cache import get_frame


def _apply_filters(df: pd.DataFrame, filters: list[dict[str, Any]]) -> pd.DataFrame:
    result = df.copy()
    for f in filters:
        field = f.get("field")
        op = f.get("op", "eq")
        value = f.get("value")
        if field not in result.columns:
            continue
        if op == "eq":
            result = result[result[field] == value]
        elif op == "neq":
            result = result[result[field] != value]
        elif op == "gt":
            result = result[result[field] > value]
        elif op == "lt":
            result = result[result[field] < value]
    return result


def _resolve_agg_name(metric: str, agg: str) -> str:
    return f"{agg}_{metric}"


def run_analysis(payload: dict[str, Any], task_id: str) -> dict[str, Any]:
    dataset_id = payload["dataset_id"]
    df = get_frame(dataset_id)
    df = _apply_filters(df, payload.get("filters", []))

    dimensions = payload.get("dimensions") or []
    metrics = payload.get("metrics") or []
    aggregations = payload.get("aggregations") or ["sum"]

    if not metrics:
        numeric_cols = df.select_dtypes(include="number").columns.tolist()
        metrics = numeric_cols[:1] if numeric_cols else []
    if not metrics:
        raise ValueError("No metrics available for analysis")

    valid_dims = [d for d in dimensions if d in df.columns]
    valid_metrics = [m for m in metrics if m in df.columns]
    if not valid_metrics:
        raise ValueError(f"Metrics not found in dataset: {metrics}")

    agg_map: dict[str, str | list[str]] = {}
    for metric in valid_metrics:
        agg_map[metric] = aggregations[0] if len(aggregations) == 1 else aggregations

    if valid_dims:
        grouped = df.groupby(valid_dims, dropna=False).agg(agg_map).reset_index()
        for metric in valid_metrics:
            for agg in aggregations:
                col = metric if len(valid_dims) == 0 else metric
                if col in grouped.columns and agg != "sum":
                    grouped.rename(columns={col: _resolve_agg_name(metric, agg)}, inplace=True)
        rows = grouped.replace({np.nan: None}).to_dict(orient="records")
    else:
        summary_row: dict[str, Any] = {}
        for metric in valid_metrics:
            for agg in aggregations:
                if agg == "sum":
                    summary_row[_resolve_agg_name(metric, agg)] = float(df[metric].sum())
                elif agg == "avg":
                    summary_row[_resolve_agg_name(metric, agg)] = float(df[metric].mean())
                elif agg == "count":
                    summary_row[_resolve_agg_name(metric, agg)] = int(df[metric].count())
                elif agg == "max":
                    summary_row[_resolve_agg_name(metric, agg)] = float(df[metric].max())
                elif agg == "min":
                    summary_row[_resolve_agg_name(metric, agg)] = float(df[metric].min())
        rows = [summary_row]

    totals: dict[str, Any] = {}
    for metric in valid_metrics:
        if metric in df.columns and pd.api.types.is_numeric_dtype(df[metric]):
            totals[_resolve_agg_name(metric, "sum")] = float(df[metric].sum())

    generated_insights: list[str] = []
    if rows and valid_dims:
        metric_col = valid_metrics[0]
        if metric_col in rows[0]:
            sorted_rows = sorted(rows, key=lambda r: r.get(metric_col) or 0, reverse=True)
            top = sorted_rows[0]
            generated_insights.append(
                f"{valid_dims[0]}={top.get(valid_dims[0])} 的 {metric_col} 最高"
            )

    return {
        "result_table": rows,
        "rows": rows,
        "totals": totals,
        "summary": totals,
        "generated_insights": generated_insights,
    }


def detect_anomalies(payload: dict[str, Any], task_id: str) -> dict[str, Any]:
    analysis_rows = payload.get("rows") or payload.get("result_table") or []
    if not analysis_rows:
        return {"anomalies": []}

    metric = payload.get("metric") or payload.get("target_field")
    dimension = payload.get("dimension") or (payload.get("group_by") or [None])[0]
    method = payload.get("method", "mom_threshold")
    threshold = float(payload.get("threshold", 0.2))

    if not metric:
        numeric_keys = [
            k
            for k, v in analysis_rows[0].items()
            if isinstance(v, (int, float)) and k != dimension
        ]
        metric = numeric_keys[0] if numeric_keys else None
    if not metric:
        return {"anomalies": []}

    anomalies: list[dict[str, Any]] = []
    values = [float(r.get(metric, 0) or 0) for r in analysis_rows]

    if method in {"mom_threshold", "rule_based"} and len(values) >= 2:
        for i in range(1, len(analysis_rows)):
            prev_val = values[i - 1]
            curr_val = values[i]
            if prev_val == 0:
                continue
            change_rate = (curr_val - prev_val) / abs(prev_val)
            if abs(change_rate) >= threshold:
                point = analysis_rows[i].get(dimension, str(i)) if dimension else str(i)
                severity = "high" if abs(change_rate) >= threshold * 1.5 else "medium"
                anomalies.append(
                    {
                        "point": str(point),
                        "dimension": dimension,
                        "metric": metric,
                        "current_value": curr_val,
                        "previous_value": prev_val,
                        "change_rate": round(change_rate, 4),
                        "reason": f"环比变化 {change_rate:.1%}，超过阈值 {threshold:.0%}",
                        "severity": severity,
                    }
                )
    elif method == "zscore" and len(values) >= 3:
        mean = float(np.mean(values))
        std = float(np.std(values))
        if std > 0:
            z_threshold = float(payload.get("threshold", 2.0))
            for i, val in enumerate(values):
                z = abs((val - mean) / std)
                if z >= z_threshold:
                    point = analysis_rows[i].get(dimension, str(i)) if dimension else str(i)
                    anomalies.append(
                        {
                            "point": str(point),
                            "metric": metric,
                            "value": val,
                            "z_score": round(z, 2),
                            "reason": f"Z-score {z:.2f} 超过阈值 {z_threshold}",
                            "severity": "high" if z >= z_threshold * 1.5 else "medium",
                        }
                    )

    return {"anomalies": anomalies}
