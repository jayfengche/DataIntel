"""LLM service with OpenAI-compatible adapter and fallback."""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

import httpx

from backend.config.llm_settings import LlmConfig, load_llm_config

logger = logging.getLogger(__name__)


class LlmService:
    def __init__(self, config: LlmConfig | None = None) -> None:
        self.config = config or load_llm_config()
        self.prompts_dir = Path(__file__).resolve().parents[2] / "prompts"

    def load_prompt(self, name: str) -> str:
        path = self.prompts_dir / f"{name}.prompt.md"
        if path.exists():
            return path.read_text(encoding="utf-8")
        return ""

    def render_prompt(self, template: str, variables: dict[str, Any]) -> str:
        result = template
        for key, value in variables.items():
            placeholder = "{{" + key + "}}"
            if isinstance(value, (dict, list)):
                rendered = json.dumps(value, ensure_ascii=False, indent=2)
            else:
                rendered = str(value)
            result = result.replace(placeholder, rendered)
        return result

    def _build_body(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        model: str | None = None,
        temperature: float | None = None,
        json_mode: bool = False,
    ) -> dict[str, Any]:
        chosen_model = model or self.config.model_default
        chosen_model_lower = chosen_model.lower()
        chosen_temp = temperature if temperature is not None else self.config.temperature_default
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]
        body: dict[str, Any] = {
            "model": chosen_model,
            "messages": messages,
            "temperature": chosen_temp,
            "max_tokens": self.config.request_max_tokens,
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        if "qwen3" in chosen_model_lower or "dashscope" in self.config.base_url:
            body.setdefault("extra_body", {})
            body["extra_body"]["enable_thinking"] = False
        return body

    async def chat(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        model: str | None = None,
        temperature: float | None = None,
        json_mode: bool = False,
    ) -> str:
        if not self.config.is_available:
            raise RuntimeError("LLM not configured")

        headers = {
            "Authorization": f"Bearer {self.config.api_key}",
            "Content-Type": "application/json",
        }
        body = self._build_body(
            system_prompt,
            user_prompt,
            model=model,
            temperature=temperature,
            json_mode=json_mode,
        )
        url = self.config.base_url.rstrip("/") + "/chat/completions"

        last_error: Exception | None = None
        for attempt in range(max(1, self.config.max_retries + 1)):
            try:
                async with httpx.AsyncClient(timeout=self.config.timeout_seconds) as client:
                    response = await client.post(url, headers=headers, json=body)
                    response.raise_for_status()
                    data = response.json()
                    return data["choices"][0]["message"]["content"]
            except httpx.HTTPStatusError as exc:
                details = exc.response.text.strip()
                last_error = RuntimeError(
                    f"HTTP {exc.response.status_code}: {details or exc}"
                )
                logger.warning("LLM call failed attempt %s: %s", attempt + 1, last_error)
            except Exception as exc:
                last_error = exc
                logger.warning("LLM call failed attempt %s: %s", attempt + 1, exc)
        raise RuntimeError(f"LLM call failed: {last_error}")

    def chat_sync(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        model: str | None = None,
        temperature: float | None = None,
        json_mode: bool = False,
    ) -> str:
        if not self.config.is_available:
            raise RuntimeError("LLM not configured")

        headers = {
            "Authorization": f"Bearer {self.config.api_key}",
            "Content-Type": "application/json",
        }
        body = self._build_body(
            system_prompt,
            user_prompt,
            model=model,
            temperature=temperature,
            json_mode=json_mode,
        )
        url = self.config.base_url.rstrip("/") + "/chat/completions"

        last_error: Exception | None = None
        for attempt in range(max(1, self.config.max_retries + 1)):
            try:
                with httpx.Client(timeout=self.config.timeout_seconds) as client:
                    response = client.post(url, headers=headers, json=body)
                    response.raise_for_status()
                    data = response.json()
                    return data["choices"][0]["message"]["content"]
            except httpx.HTTPStatusError as exc:
                details = exc.response.text.strip()
                last_error = RuntimeError(
                    f"HTTP {exc.response.status_code}: {details or exc}"
                )
                logger.warning("LLM sync call failed attempt %s: %s", attempt + 1, last_error)
            except Exception as exc:
                last_error = exc
                logger.warning("LLM sync call failed attempt %s: %s", attempt + 1, exc)
        raise RuntimeError(f"LLM call failed: {last_error}")

    @staticmethod
    def extract_json(text: str) -> dict[str, Any]:
        text = text.strip()
        if text.startswith("```"):
            text = re.sub(r"^```(?:json)?\n?", "", text)
            text = re.sub(r"\n?```$", "", text)
        start = text.find("{")
        end = text.rfind("}")
        if start >= 0 and end > start:
            text = text[start : end + 1]
        return json.loads(text)


_llm: LlmService | None = None


def get_llm_service() -> LlmService:
    global _llm
    if _llm is None:
        _llm = LlmService()
    return _llm


def reset_llm_service() -> None:
    global _llm
    _llm = None
    load_llm_config.cache_clear()
