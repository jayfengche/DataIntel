"""In-memory DataFrame cache keyed by dataset_id."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

_frames: dict[str, pd.DataFrame] = {}
_paths: dict[str, Path] = {}


def register_frame(dataset_id: str, df: pd.DataFrame, file_path: Path) -> None:
    _frames[dataset_id] = df
    _paths[dataset_id] = file_path


def get_frame(dataset_id: str) -> pd.DataFrame:
    if dataset_id not in _frames:
        raise KeyError(f"Dataset not loaded: {dataset_id}")
    return _frames[dataset_id]


def get_path(dataset_id: str) -> Path:
    if dataset_id not in _paths:
        raise KeyError(f"Dataset path not found: {dataset_id}")
    return _paths[dataset_id]
