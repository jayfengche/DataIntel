"""LLM configuration."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from backend.config.settings import get_settings

SUPPORTED_LLM_MODELS: tuple[str, ...] = (
    "qwen3.6-plus-2026-04-02-plus",
    "qwen3.7-plus",
    "qwen-plus-2025-07-28",
)


@dataclass(frozen=True)
class LlmConfig:
    provider: str
    api_key: str
    base_url: str
    model_default: str
    model_understanding: str | None
    model_report: str | None
    timeout_seconds: int
    max_retries: int
    request_max_tokens: int
    temperature_default: float
    temperature_understanding: float | None
    temperature_report: float | None
    enable_prompt_log: bool
    mask_sensitive_fields: bool

    @property
    def is_available(self) -> bool:
        return bool(self.api_key and self.api_key not in {"", "your_api_key_here", "replace_me"})


def is_supported_llm_model(model: str | None) -> bool:
    return model is None or model in SUPPORTED_LLM_MODELS


@lru_cache
def load_llm_config() -> LlmConfig:
    from backend.bootstrap import ensure_env_loaded

    ensure_env_loaded()
    import os
    return LlmConfig(
        provider=os.getenv("LLM_PROVIDER", "openai_compatible"),
        api_key=os.getenv("LLM_API_KEY", ""),
        base_url=os.getenv("LLM_BASE_URL", ""),
        model_default=os.getenv("LLM_MODEL_DEFAULT", "gpt-4.1-mini"),
        model_understanding=os.getenv("LLM_MODEL_UNDERSTANDING"),
        model_report=os.getenv("LLM_MODEL_REPORT"),
        timeout_seconds=int(os.getenv("LLM_TIMEOUT_SECONDS", "30")),
        max_retries=int(os.getenv("LLM_MAX_RETRIES", "1")),
        request_max_tokens=int(os.getenv("LLM_REQUEST_MAX_TOKENS", "4096")),
        temperature_default=float(os.getenv("LLM_TEMPERATURE_DEFAULT", "0.3")),
        temperature_understanding=(
            float(os.getenv("LLM_TEMPERATURE_UNDERSTANDING"))
            if os.getenv("LLM_TEMPERATURE_UNDERSTANDING")
            else None
        ),
        temperature_report=(
            float(os.getenv("LLM_TEMPERATURE_REPORT"))
            if os.getenv("LLM_TEMPERATURE_REPORT")
            else None
        ),
        enable_prompt_log=os.getenv("LLM_ENABLE_PROMPT_LOG", "false").lower() == "true",
        mask_sensitive_fields=os.getenv("LLM_MASK_SENSITIVE_FIELDS", "true").lower() == "true",
    )
