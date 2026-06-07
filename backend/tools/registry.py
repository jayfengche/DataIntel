"""Tool registry and execution wrapper."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Callable

from backend.models.schemas import ToolError, ToolResponse, new_id, utc_now


@dataclass
class ToolDefinition:
    name: str
    display_name: str
    description: str
    category: str
    handler: Callable[[dict[str, Any], str], dict[str, Any]]
    timeout_seconds: int = 30
    retryable: bool = True
    audit_enabled: bool = True


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, ToolDefinition] = {}

    def register(self, tool: ToolDefinition) -> None:
        self._tools[tool.name] = tool

    def get(self, name: str) -> ToolDefinition:
        if name not in self._tools:
            raise KeyError(f"Unknown tool: {name}")
        return self._tools[name]

    def list_tools(self) -> list[dict[str, Any]]:
        return [
            {
                "name": t.name,
                "display_name": t.display_name,
                "description": t.description,
                "category": t.category,
            }
            for t in self._tools.values()
        ]

    def execute(
        self,
        tool_name: str,
        task_id: str,
        payload: dict[str, Any],
        called_by: str = "analysis_agent",
    ) -> ToolResponse:
        request_id = new_id("req")
        tool = self.get(tool_name)
        start = time.perf_counter()
        try:
            data = tool.handler(payload, task_id)
            duration_ms = int((time.perf_counter() - start) * 1000)
            return ToolResponse(
                request_id=request_id,
                task_id=task_id,
                tool_name=tool_name,
                success=True,
                data=data,
                duration_ms=duration_ms,
                timestamp=utc_now(),
            )
        except Exception as exc:
            duration_ms = int((time.perf_counter() - start) * 1000)
            return ToolResponse(
                request_id=request_id,
                task_id=task_id,
                tool_name=tool_name,
                success=False,
                error=ToolError(
                    code="TOOL_EXECUTION_FAILED",
                    message=str(exc),
                    details={"called_by": called_by},
                ),
                duration_ms=duration_ms,
                timestamp=utc_now(),
            )


_registry: ToolRegistry | None = None


def get_tool_registry() -> ToolRegistry:
    global _registry
    if _registry is None:
        from backend.tools import register_all_tools

        _registry = ToolRegistry()
        register_all_tools(_registry)
    return _registry
