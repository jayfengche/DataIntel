"""Streamlit renderer for orchestrator progress events."""

from __future__ import annotations

from typing import Callable

import streamlit as st

from backend.orchestrator.progress_events import ProgressEvent

STATUS_ICONS = {
    "running": "🔄",
    "success": "✅",
    "error": "❌",
    "warning": "⚠️",
}


class StreamlitProgressRenderer:
    """Append-only timeline that refreshes as orchestrator emits events."""

    def __init__(self, progress_bar, *, estimated_steps: int = 10, ui=None) -> None:
        self.ui = ui or st
        self.progress_bar = progress_bar
        self.estimated_steps = estimated_steps
        self.events: list[ProgressEvent] = []
        self.steps_placeholder = self.ui.empty()
        self._step_index = 0

    def callback(self, event: ProgressEvent) -> None:
        if (
            self.events
            and self.events[-1].phase == event.phase
            and self.events[-1].status == "running"
        ):
            self.events[-1] = event
        else:
            self.events.append(event)
        self._step_index += 1
        pct = min(95, int(self._step_index / self.estimated_steps * 100))
        self.progress_bar.progress(pct, text=event.title)
        self._render()

    def as_callback(self) -> Callable[[ProgressEvent], None]:
        return self.callback

    def complete(self, *, success: bool, label: str) -> None:
        if self.events and self.events[-1].status == "running":
            last = self.events[-1]
            self.events[-1] = ProgressEvent(
                phase=last.phase,
                title=last.title,
                message=last.message,
                status="success" if success else "error",
                next_step=last.next_step,
                data=last.data,
            )
            self._render()
        self.progress_bar.progress(100, text=label)

    def export_trace(self, question: str, *, status: str) -> dict:
        return {
            "question": question,
            "status": status,
            "events": [
                {
                    "phase": event.phase,
                    "title": event.title,
                    "message": event.message,
                    "status": event.status,
                    "next_step": event.next_step,
                    "data": event.data,
                }
                for event in self.events
            ],
        }

    def _render(self) -> None:
        with self.steps_placeholder.container():
            st.markdown('<div class="di-progress-timeline">', unsafe_allow_html=True)
            for index, event in enumerate(self.events, start=1):
                icon = STATUS_ICONS.get(event.status, "•")
                st.markdown(
                    f'<div class="di-progress-step">'
                    f'<div class="di-progress-step-title">{index}. {icon} {event.title}</div>'
                    f"</div>",
                    unsafe_allow_html=True,
                )
                if event.message:
                    self.ui.caption(event.message)
                if event.next_step:
                    self.ui.markdown(f"**下一步：** {event.next_step}")
                if event.data:
                    with self.ui.expander("查看输入 / 返回详情", expanded=False):
                        self.ui.json(event.data)
            st.markdown("</div>", unsafe_allow_html=True)


def render_trace_timeline(events: list[dict], *, ui=None) -> None:
    ui = ui or st
    for index, event in enumerate(events, start=1):
        icon = STATUS_ICONS.get(event.get("status", ""), "•")
        ui.markdown(
            f'<div class="di-progress-step">'
            f'<div class="di-progress-step-title">{index}. {icon} {event.get("title", "")}</div>'
            f"</div>",
            unsafe_allow_html=True,
        )
        if event.get("message"):
            ui.caption(event["message"])
        if event.get("next_step"):
            ui.markdown(f"**下一步：** {event['next_step']}")
        if event.get("data"):
            with ui.expander("查看输入 / 返回详情", expanded=False):
                ui.json(event["data"])
