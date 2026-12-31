"""Autonomous AI coding agent package."""

from app.agent.assistant import CodingAssistant
from app.agent.context import (
    DEFAULT_CONTEXT_BUDGET_CHARS,
    ContextBundle,
    ContextSource,
    FileAttachment,
    SelectionAttachment,
    build_assistant_context,
    extract_search_terms,
)
from app.agent.orchestrator import AgentRun, AgentRunManager, AgentToolLog, OperatingMode, READ_ONLY_TOOLS
from app.agent.parser import ParsedToolCall, ParseResult, parse_tool_calls, validate_tool_call
from app.agent.plan import ExecutionPlan, PlanStep, parse_execution_plan
from app.agent.risk import classify_command_risk
from app.agent.tools import TOOL_DEFINITIONS, AgentToolExecutor, ToolResult, get_tool_catalog

__all__ = [
    "AgentRun",
    "AgentRunManager",
    "AgentToolExecutor",
    "AgentToolLog",
    "CodingAssistant",
    "ContextBundle",
    "ContextSource",
    "DEFAULT_CONTEXT_BUDGET_CHARS",
    "ExecutionPlan",
    "FileAttachment",
    "OperatingMode",
    "ParseResult",
    "ParsedToolCall",
    "PlanStep",
    "READ_ONLY_TOOLS",
    "SelectionAttachment",
    "TOOL_DEFINITIONS",
    "ToolResult",
    "build_assistant_context",
    "classify_command_risk",
    "extract_search_terms",
    "get_tool_catalog",
    "parse_execution_plan",
    "parse_tool_calls",
    "validate_tool_call",
]
