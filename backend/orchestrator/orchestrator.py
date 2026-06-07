"""Central orchestrator coordinating agents and task lifecycle."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from backend.agents.analysis_agent import analysis_agent
from backend.agents.report_agent import report_agent
from backend.agents.understanding_agent import understanding_agent
from backend.models.schemas import (
    ConversationTurn,
    ExecutionLogEntry,
    TaskContext,
    TaskStatus,
    new_id,
)
from backend.orchestrator.progress_events import ProgressEvent, plan_summary, tool_progress_event
from backend.storage.database import get_storage


class Orchestrator:
    def __init__(self) -> None:
        self.storage = get_storage()

    def _log_tool(
        self, context: TaskContext, tool_resp: Any, step_name: str
    ) -> None:
        entry = ExecutionLogEntry(
            task_id=context.task_id,
            step_name=step_name,
            actor_type="tool",
            actor_name=tool_resp.tool_name,
            input_summary={"task_id": context.task_id},
            output_summary={
                "success": tool_resp.success,
                "duration_ms": tool_resp.duration_ms,
                "error": tool_resp.error.model_dump() if tool_resp.error else None,
            },
            status="success" if tool_resp.success else "failed",
            duration_ms=tool_resp.duration_ms,
            error_message=tool_resp.error.message if tool_resp.error else None,
        )
        self.storage.add_log(entry)

    def _log_agent(
        self,
        context: TaskContext,
        agent_name: str,
        input_summary: dict[str, Any],
        output_summary: dict[str, Any],
        duration_ms: int,
        status: str = "success",
        error_message: str | None = None,
    ) -> None:
        entry = ExecutionLogEntry(
            task_id=context.task_id,
            step_name=agent_name,
            actor_type="agent",
            actor_name=agent_name,
            input_summary=input_summary,
            output_summary=output_summary,
            status=status,
            duration_ms=duration_ms,
            error_message=error_message,
        )
        self.storage.add_log(entry)

    def _emit(
        self,
        callback: Callable[[ProgressEvent], None] | None,
        *,
        phase: str,
        title: str,
        message: str,
        status: str = "running",
        next_step: str | None = None,
        data: dict[str, Any] | None = None,
    ) -> None:
        if callback:
            callback(
                ProgressEvent(
                    phase=phase,
                    title=title,
                    message=message,
                    status=status,
                    next_step=next_step,
                    data=data,
                )
            )

    def run_task(
        self,
        context: TaskContext,
        progress_callback: Callable[[ProgressEvent], None] | None = None,
    ) -> TaskContext:
        if not context.dataset:
            context.status = TaskStatus.FAILED
            context.error_message = "未绑定数据集"
            self.storage.save_task(context)
            return context

        dataset_id = context.dataset.dataset_id
        start = time.perf_counter()

        self._emit(
            progress_callback,
            phase="start",
            title="开始分析任务",
            message=f"用户问题：{context.user_question}",
            status="running",
            next_step="理解 Agent 解析问题并制定分析计划",
        )

        try:
            self._emit(
                progress_callback,
                phase="understanding",
                title="理解问题",
                message="正在解析自然语言问题，匹配指标与维度…",
                status="running",
                next_step="输出结构化分析计划",
            )
            u_start = time.perf_counter()
            plan = understanding_agent.run(
                context.user_question,
                context.dataset,
                context.conversation_summary,
                context.llm_model,
            )
            context.plan = plan
            self._log_agent(
                context,
                "understanding_agent",
                {"question": context.user_question, "llm_model": context.llm_model},
                plan.model_dump(),
                int((time.perf_counter() - u_start) * 1000),
            )

            if plan.need_clarification:
                self._emit(
                    progress_callback,
                    phase="understanding",
                    title="需要补充信息",
                    message=plan.clarification_question or "当前信息不足以继续分析",
                    status="warning",
                    next_step="请在界面补充说明后再次提交",
                    data=plan.model_dump(),
                )
                context.status = TaskStatus.NEED_CLARIFICATION
                self.storage.save_task(context, dataset_id)
                session = self.storage.get_session(context.session_id)
                if session:
                    session.latest_task_id = context.task_id
                    self.storage.update_session(session)
                return context

            self._emit(
                progress_callback,
                phase="understanding",
                title="理解完成",
                message=plan_summary(plan),
                status="success",
                next_step="Analysis Agent 调用 inspect_schema / run_analysis 等工具",
                data=plan.model_dump(),
            )

            context.status = TaskStatus.UNDERSTOOD
            self.storage.save_task(context, dataset_id)

            self._emit(
                progress_callback,
                phase="analysis",
                title="执行分析",
                message="按分析计划调用工具，完成统计、异常检测与图表生成…",
                status="running",
                next_step="调用 inspect_schema 检查数据结构",
            )
            a_start = time.perf_counter()

            def tool_callback(resp: Any, step_name: str, tool_input: dict[str, Any] | None = None) -> None:
                self._log_tool(context, resp, step_name)
                if progress_callback:
                    progress_callback(
                        tool_progress_event(
                            resp,
                            step_name,
                            tool_input,
                            next_step="继续执行后续分析工具",
                        )
                    )

            analysis, chart_paths = analysis_agent.run(
                plan,
                context.dataset,
                context.task_id,
                log_callback=tool_callback,
            )
            context.analysis_result = analysis
            context.chart_paths = chart_paths
            context.status = TaskStatus.ANALYZED
            row_count = 0
            if analysis.tables:
                row_count = len(analysis.tables[0].get("rows", []))
            self._emit(
                progress_callback,
                phase="analysis",
                title="分析完成",
                message=(
                    f"已得到汇总指标 {len(analysis.summary_metrics)} 项、"
                    f"结果表 {row_count} 行、图表 {len(chart_paths)} 张"
                ),
                status="success",
                next_step="Report Agent 生成自然语言报告",
                data=analysis.model_dump(),
            )
            self._log_agent(
                context,
                "analysis_agent",
                {"plan": plan.model_dump()},
                analysis.model_dump(),
                int((time.perf_counter() - a_start) * 1000),
            )
            self.storage.save_task(context, dataset_id)

            self._emit(
                progress_callback,
                phase="report",
                title="生成报告",
                message="正在将分析结果整理为可读结论…",
                status="running",
                next_step="写入会话摘要与执行日志",
            )
            r_start = time.perf_counter()
            report = report_agent.run(
                context.user_question,
                plan,
                analysis,
                context.task_id,
                context.llm_model,
            )
            context.report_result = report
            context.status = TaskStatus.REPORTED
            self._emit(
                progress_callback,
                phase="report",
                title="报告完成",
                message=report.headline,
                status="success",
                next_step="任务收尾并展示结果",
                data=report.model_dump(),
            )
            self._log_agent(
                context,
                "report_agent",
                {"analysis_summary": analysis.summary_metrics, "llm_model": context.llm_model},
                report.model_dump(),
                int((time.perf_counter() - r_start) * 1000),
            )

            context.status = TaskStatus.COMPLETED
            self.storage.save_task(context, dataset_id)

            summary = report.headline
            session = self.storage.get_session(context.session_id)
            if session:
                session.latest_task_id = context.task_id
                session.latest_summary = summary
                session.active_dataset_id = dataset_id
                self.storage.update_session(session)

            self.storage.add_turn(
                ConversationTurn(
                    session_id=context.session_id,
                    task_id=context.task_id,
                    user_message=context.user_question,
                    system_response=summary,
                )
            )

            self._log_agent(
                context,
                "orchestrator",
                {"task_id": context.task_id},
                {"status": "completed"},
                int((time.perf_counter() - start) * 1000),
            )
            self._emit(
                progress_callback,
                phase="done",
                title="全部分析流程完成",
                message=summary,
                status="success",
            )
        except Exception as exc:
            self._emit(
                progress_callback,
                phase="error",
                title="分析失败",
                message=str(exc),
                status="error",
            )
            context.status = TaskStatus.FAILED
            context.error_message = str(exc)
            self.storage.save_task(context, dataset_id)
            self._log_agent(
                context,
                "orchestrator",
                {"task_id": context.task_id},
                {},
                int((time.perf_counter() - start) * 1000),
                status="failed",
                error_message=str(exc),
            )

        return context

    def create_and_run(
        self,
        session_id: str,
        question: str,
        dataset_profile: Any,
        conversation_summary: str = "",
    ) -> TaskContext:
        context = TaskContext(
            session_id=session_id,
            task_id=new_id("task"),
            user_question=question,
            dataset=dataset_profile,
            conversation_summary=conversation_summary,
        )
        self.storage.save_task(context, dataset_profile.dataset_id)
        return self.run_task(context)


_orchestrator: Orchestrator | None = None


def get_orchestrator() -> Orchestrator:
    global _orchestrator
    if _orchestrator is None:
        _orchestrator = Orchestrator()
    return _orchestrator
