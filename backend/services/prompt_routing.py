"""Heuristics for routing sidebar input between analysis and general chat."""

from __future__ import annotations

import re

SMALL_TALK_PATTERN = re.compile(
    r"^(你好|您好|嗨|哈喽|hello|hi|hey|早上好|上午好|中午好|下午好|晚上好|在吗|谢谢|多谢|辛苦了|你好呀)[\s!！,，。.?？]*$",
    re.IGNORECASE,
)

GENERAL_QA_PATTERN = re.compile(
    r"^(who are you|what is .+|.+是什么意思|.+是什么|.+是啥|.+怎么理解|.+如何理解|.+怎么计算|.+如何计算)[\s?？]*$",
    re.IGNORECASE,
)

GENERAL_QA_PREFIXES: tuple[str, ...] = (
    "什么是",
    "什么意思",
    "怎么理解",
    "解释一下",
    "介绍一下",
    "请解释",
    "请介绍",
    "你是谁",
    "你能做什么",
    "你可以做什么",
)

ANALYSIS_KEYWORDS: tuple[str, ...] = (
    "分析",
    "统计",
    "汇总",
    "对比",
    "趋势",
    "预测",
    "分组",
    "筛选",
    "图表",
    "报表",
    "数据",
    "表格",
    "excel",
    "csv",
    "字段",
    "列",
    "行",
    "均值",
    "总和",
    "最大",
    "最小",
    "排名",
    "异常",
    "完成率",
)


def should_route_to_general_chat(prompt: str, *, has_dataset: bool) -> bool:
    text = prompt.strip()
    if not text:
        return True
    if not has_dataset:
        return True

    lowered = text.lower()
    if SMALL_TALK_PATTERN.fullmatch(text):
        return True
    if any(text.startswith(prefix) for prefix in GENERAL_QA_PREFIXES):
        return True
    if GENERAL_QA_PATTERN.fullmatch(text):
        return True
    if any(keyword in lowered for keyword in ANALYSIS_KEYWORDS):
        return False
    return False