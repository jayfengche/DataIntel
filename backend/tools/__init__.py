"""Register all tools with the registry."""

from __future__ import annotations

from backend.tools.analysis_tools import detect_anomalies, run_analysis
from backend.tools.data_tools import inspect_schema, read_dataset
from backend.tools.registry import ToolDefinition, ToolRegistry
from backend.tools.viz_tools import build_chart, generate_report


def register_all_tools(registry: ToolRegistry) -> None:
    registry.register(
        ToolDefinition(
            name="read_dataset",
            display_name="数据读取工具",
            description="读取 Excel/CSV 并返回字段、预览和规模信息",
            category="data",
            handler=read_dataset,
        )
    )
    registry.register(
        ToolDefinition(
            name="inspect_schema",
            display_name="结构检测工具",
            description="识别字段类型、空值、重复值和候选指标列",
            category="schema",
            handler=inspect_schema,
        )
    )
    registry.register(
        ToolDefinition(
            name="run_analysis",
            display_name="统计分析工具",
            description="执行筛选、分组、聚合等统计分析",
            category="analysis",
            handler=run_analysis,
        )
    )
    registry.register(
        ToolDefinition(
            name="detect_anomalies",
            display_name="异常检测工具",
            description="识别环比、Z-score 等异常并输出依据",
            category="analysis",
            handler=detect_anomalies,
        )
    )
    registry.register(
        ToolDefinition(
            name="build_chart",
            display_name="图表生成工具",
            description="根据结构化结果生成图表文件",
            category="viz",
            handler=build_chart,
        )
    )
    registry.register(
        ToolDefinition(
            name="generate_report",
            display_name="报告导出工具",
            description="将分析结果导出为 Markdown 报告",
            category="report",
            handler=generate_report,
        )
    )
