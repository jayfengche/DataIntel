"""Data reading and schema inspection tools."""

from __future__ import annotations

import re
import warnings
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from backend.models.schemas import new_id
from backend.tools.dataset_cache import register_frame


DATE_LIKE_PATTERN = re.compile(
    r"^(?:\d{4}[-/]\d{1,2}(?:[-/]\d{1,2})?|\d{1,2}[-/]\d{1,2}[-/]\d{2,4}|\d{4}[-/]?Q[1-4]|\d{4}年\d{1,2}月\d{1,2}日)"
)


def _normalize_datetime_sample(sample: pd.Series) -> pd.Series:
    sample_text = sample.astype(str).str.strip()
    normalized = sample_text.str.replace(r"^(\d{4})/Q([1-4])$", r"\1-Q\2", regex=True)
    normalized = normalized.str.replace("年", "-", regex=False)
    normalized = normalized.str.replace("月", "-", regex=False)
    normalized = normalized.str.replace("日", "", regex=False)
    return normalized


def _infer_type(series: pd.Series) -> str:
    if pd.api.types.is_datetime64_any_dtype(series):
        return "datetime"
    if pd.api.types.is_bool_dtype(series):
        return "boolean"
    if pd.api.types.is_numeric_dtype(series):
        return "number"
    sample = series.dropna().head(20)
    if len(sample) > 0:
        sample_text = sample.astype(str).str.strip()
        date_hint_ratio = sample_text.str.match(DATE_LIKE_PATTERN).mean()
        if date_hint_ratio <= 0.5:
            return "string"
        normalized_sample = _normalize_datetime_sample(sample)
        with warnings.catch_warnings():
            warnings.filterwarnings(
                "ignore",
                message="Could not infer format, so each element will be parsed individually",
                category=UserWarning,
            )
            parsed = pd.to_datetime(normalized_sample, errors="coerce", format="mixed")
        if parsed.notna().mean() > 0.8:
            return "datetime"
    return "string"


def read_dataset(payload: dict[str, Any], task_id: str) -> dict[str, Any]:
    file_path = Path(payload["file_path"])
    if not file_path.exists():
        raise FileNotFoundError(f"File not found: {file_path}")

    suffix = file_path.suffix.lower()
    if suffix not in {".csv", ".xlsx", ".xls"}:
        raise ValueError(f"Unsupported file format: {suffix}")

    preview_rows = int(payload.get("preview_rows", 20))
    sheet_name = payload.get("sheet_name")

    if suffix == ".csv":
        df = pd.read_csv(file_path)
    else:
        df = pd.read_excel(file_path, sheet_name=sheet_name or 0)

    dataset_id = payload.get("dataset_id") or new_id("ds")
    register_frame(dataset_id, df, file_path)

    columns = [
        {"name": str(col), "inferred_type": _infer_type(df[col])} for col in df.columns
    ]
    preview = df.head(preview_rows).replace({np.nan: None}).to_dict(orient="records")

    return {
        "dataset_id": dataset_id,
        "file_name": file_path.name,
        "row_count": len(df),
        "column_count": len(df.columns),
        "columns": columns,
        "preview_rows": preview,
    }


def inspect_schema(payload: dict[str, Any], task_id: str) -> dict[str, Any]:
    from backend.tools.dataset_cache import get_frame

    dataset_id = payload["dataset_id"]
    sample_limit = int(payload.get("sample_limit", 200))
    df = get_frame(dataset_id).head(sample_limit)

    missing_rate: dict[str, float] = {}
    fields: list[dict[str, Any]] = []
    suspected_date: list[str] = []
    suspected_metric: list[str] = []

    for col in df.columns:
        null_ratio = float(df[col].isna().mean())
        missing_rate[str(col)] = round(null_ratio, 4)
        inferred = _infer_type(df[col])
        semantic = "metric" if inferred == "number" else "dimension"
        if inferred == "datetime":
            semantic = "time"
            suspected_date.append(str(col))
        elif inferred == "number":
            suspected_metric.append(str(col))

        fields.append(
            {
                "name": str(col),
                "semantic_type": semantic,
                "inferred_type": inferred,
                "null_ratio": null_ratio,
                "distinct_count": int(df[col].nunique(dropna=True)),
            }
        )

    duplicate_count = int(df.duplicated().sum())

    return {
        "fields": fields,
        "quality_summary": {
            "missing_rate": missing_rate,
            "duplicate_count": duplicate_count,
            "has_duplicate_rows": duplicate_count > 0,
            "suspected_date_columns": suspected_date,
            "suspected_metric_columns": suspected_metric,
            "missing_fields": [c for c, r in missing_rate.items() if r >= 0.5],
        },
    }
