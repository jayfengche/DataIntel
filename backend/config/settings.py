"""Application settings loaded from environment variables."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "local"
    app_debug: bool = True
    app_data_dir: str = "./data"
    app_log_level: str = "INFO"
    upload_max_file_mb: int = 20

    @property
    def data_dir(self) -> Path:
        root = Path(self.app_data_dir).resolve()
        root.mkdir(parents=True, exist_ok=True)
        return root

    @property
    def uploads_dir(self) -> Path:
        path = self.data_dir / "uploads"
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def artifacts_dir(self) -> Path:
        path = self.data_dir / "artifacts"
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def reports_dir(self) -> Path:
        path = self.data_dir / "reports"
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def logs_dir(self) -> Path:
        path = self.data_dir / "logs"
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def db_path(self) -> Path:
        return self.data_dir / "datintel.db"


@lru_cache
def get_settings() -> Settings:
    from backend.bootstrap import ensure_env_loaded

    ensure_env_loaded()
    return Settings()
