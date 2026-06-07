"""Data understanding agent - converts NL questions to analysis plans."""

from __future__ import annotations

import logging

from backend.config.llm_settings import load_llm_config
from backend.llm.llm_service import get_llm_service
from backend.llm.response_parser import normalize_understanding
from backend.models.schemas import DatasetProfile, UnderstandingOutput


logger = logging.getLogger(__name__)

INTENT_KEYWORDS = {
    "trend_analysis": ["趋势", "走势", "变化", "trend", "month", "月份", "时间"],
    "compare_analysis": ["对比", "比较", "compare", "region", "区域", "分类"],
    "ratio_analysis": ["占比", "比例", "贡献", "ratio", "percent"],
    "anomaly_analysis": ["异常", "波动", "突变", "anomaly", "outlier"],
}


def _find_column(columns: list[str], candidates: list[str]) -> str | None:
    lower_map = {c.lower(): c for c in columns}
    for cand in candidates:
        for col_lower, col in lower_map.items():
            if cand in col_lower or col_lower in cand:
                return col
    return None


def _has_follow_up_clarification(question: str) -> bool:
    return "追问/补充:" in question or "补充说明:" in question


def _rule_based_understand(
    question: str,
    dataset: DatasetProfile,
    conversation_summary: str,
) -> UnderstandingOutput:
    col_names = [c.name for c in dataset.columns]
    numeric_cols = [c.name for c in dataset.columns if c.inferred_type == "number"]
    date_cols = [c.name for c in dataset.columns if c.inferred_type == "datetime"]
    string_cols = [c.name for c in dataset.columns if c.inferred_type == "string"]

    main_q, supplemental = question, ""
    if "追问/补充:" in question:
        main_q, supplemental = question.split("追问/补充:", 1)
        main_q = main_q.strip()
        supplemental = supplemental.strip()

    q_lower = question.lower()
    intent = "compare_analysis"
    for name, keywords in INTENT_KEYWORDS.items():
        if any(kw in question or kw in q_lower for kw in keywords):
            intent = name
            break

    metrics: list[str] = []
    for col in col_names:
        if col in main_q and col in numeric_cols and col not in metrics:
            metrics.append(col)
    for cand in ["sales", "profit", "amount", "revenue", "销售额", "利润", "台数", "数量"]:
        matched = _find_column(col_names, [cand])
        if matched and matched not in metrics:
            metrics.append(matched)
    if not metrics and numeric_cols:
        for col in numeric_cols:
            if any(k in question.lower() or k in col.lower() for k in ["sales", "profit", "销", "利"]):
                metrics.append(col)
    if not metrics and numeric_cols:
        metrics = [numeric_cols[0]]

    dimensions: list[str] = []
    dim_hints = [
        (["分公司", "分支"], ["分公司", "branch", "region"]),
        (["销售阶段", "阶段"], ["销售阶段", "stage"]),
        (["非标", "非标等级"], ["非标", "等级"]),
        (["区域"], ["region", "区域"]),
    ]
    dim_source = supplemental or main_q
    for hints, col_candidates in dim_hints:
        if any(h in dim_source for h in hints):
            matched = _find_column(col_names, col_candidates)
            if matched and matched not in dimensions:
                dimensions.append(matched)
                break
    if not dimensions:
        for cand in ["region", "month", "category", "区域", "月份", "类别", "分公司", "销售阶段", "非标"]:
            matched = _find_column(col_names, [cand])
            if matched:
                dimensions.append(matched)
    if intent == "trend_analysis" and date_cols:
        dimensions = [date_cols[0]] if date_cols[0] not in dimensions else dimensions
    elif intent == "compare_analysis" and string_cols:
        dim = _find_column(string_cols, ["region", "category", "month"])
        if dim and dim not in dimensions:
            dimensions.append(dim)
    if not dimensions and string_cols:
        dimensions = [string_cols[0]]

    if not metrics:
        return UnderstandingOutput(
            intent=intent,
            need_clarification=True,
            clarification_question="请说明要分析哪个数值指标字段？",
            analysis_plan=[],
        )

    chart_type = "line" if intent == "trend_analysis" else "bar"
    if intent == "ratio_analysis":
        chart_type = "pie"

    plan_steps = [
        f"按 {', '.join(dimensions) or '整体'} 汇总 {', '.join(metrics)}",
        "计算汇总指标与对比结果",
    ]
    if intent in {"trend_analysis", "anomaly_analysis"} or any(
        k in question for k in ["异常", "波动"]
    ):
        plan_steps.append("识别异常波动点")
    plan_steps.append(f"生成{chart_type}图表与结论")

    return UnderstandingOutput(
        intent=intent,
        metrics=metrics,
        dimensions=dimensions,
        filters=[],
        time_granularity="month" if _find_column(col_names, ["month"]) else None,
        need_clarification=False,
        analysis_plan=plan_steps,
        chart_type=chart_type,
    )


class UnderstandingAgent:
    def run(
        self,
        question: str,
        dataset: DatasetProfile,
        conversation_summary: str = "",
        llm_model: str | None = None,
    ) -> UnderstandingOutput:
        config = load_llm_config()
        if config.is_available:
            try:
                plan = self._llm_understand(question, dataset, conversation_summary, llm_model)
                if plan.need_clarification and _has_follow_up_clarification(question):
                    logger.info(
                        "User already provided clarification, falling back to rules"
                    )
                    rule_plan = _rule_based_understand(
                        question, dataset, conversation_summary
                    )
                    if not rule_plan.need_clarification:
                        return rule_plan
                return plan
            except Exception as exc:
                logger.warning("LLM understanding failed, fallback to rules: %s", exc)
        return _rule_based_understand(question, dataset, conversation_summary)

    def _llm_understand(
        self,
        question: str,
        dataset: DatasetProfile,
        conversation_summary: str,
        llm_model: str | None,
    ) -> UnderstandingOutput:
        llm = get_llm_service()
        template = llm.load_prompt("understanding_agent")
        profile = {
            "dataset_id": dataset.dataset_id,
            "columns": [c.model_dump() for c in dataset.columns],
            "row_count": dataset.row_count,
            "quality_summary": dataset.quality_summary,
        }
        user_prompt = llm.render_prompt(
            template,
            {
                "user_question": question,
                "dataset_profile": profile,
                "conversation_summary": conversation_summary or "无",
            },
        )
        if _has_follow_up_clarification(question):
            user_prompt += (
                "\n\n注意：问题末尾「追问/补充」是用户对澄清问题的回答。"
                "必须据此制定分析计划，need_clarification 必须为 false。"
            )
        cfg = load_llm_config()
        system = "你是数据理解 Agent，只输出 JSON，不编造分析结论。"
        model = llm_model or cfg.model_understanding or cfg.model_default
        temp = cfg.temperature_understanding or cfg.temperature_default
        raw = llm.chat_sync(
            system, user_prompt, model=model, temperature=temp, json_mode=True
        )
        data = llm.extract_json(raw)
        data = normalize_understanding(data)
        return UnderstandingOutput.model_validate(data)


understanding_agent = UnderstandingAgent()
