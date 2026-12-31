"""Structured tool-call parsing and schema validation for text-based local models.

Works with any compatible model (Qwen Coder, Llama, DeepSeek, StarCoder, etc.)
without relying exclusively on native provider function-calling APIs.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from app.agent.tools import TOOL_DEFINITIONS

# Matches ```tool_call ... ```, <tool_call>...</tool_call>, or ```json ... ``` containing a tool object.
_TOOL_FENCE_RE = re.compile(r"```tool_call\s*(\{.*?\})\s*```", re.DOTALL | re.IGNORECASE)
_XML_TAG_RE = re.compile(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", re.DOTALL | re.IGNORECASE)
_JSON_FENCE_RE = re.compile(r"```json\s*(\{.*?\})\s*```", re.DOTALL | re.IGNORECASE)

MAX_TOOL_CALLS_PER_TURN = 8
MAX_ARG_STRING_CHARS = 250_000
_ENUM_ARGS: dict[tuple[str, str], frozenset[str]] = {
    ("inspect_git", "action"): frozenset({"status", "diff", "log", "branch"}),
    ("execute_terminal", "shell"): frozenset({"powershell", "cmd", "bash"}),
    ("run_tests", "framework"): frozenset({"auto", "pytest", "unittest", "npm", "typescript", "php", "phpunit", "sql"}),
}
_NUMERIC_BOUNDS: dict[tuple[str, str], tuple[float, float]] = {
    ("execute_terminal", "timeout_seconds"): (5.0, 600.0),
    ("execute_python", "timeout_seconds"): (5.0, 600.0),
    ("run_tests", "timeout_seconds"): (5.0, 600.0),
    ("search_files", "limit"): (1.0, 200.0),
}


@dataclass(frozen=True)
class ParsedToolCall:
    tool: str
    arguments: dict[str, Any]
    raw: str


@dataclass(frozen=True)
class ParseResult:
    calls: list[ParsedToolCall]
    parse_error: str | None = None
    cleaned_text: str = ""


def _normalize_candidate(obj: Any, raw: str) -> ParsedToolCall | None:
    if not isinstance(obj, dict):
        return None
    tool_name = obj.get("tool") or obj.get("name")
    if not isinstance(tool_name, str) or not tool_name.strip():
        return None
    raw_args = obj.get("arguments", obj.get("args", {}))
    if not isinstance(raw_args, dict):
        raise ValueError(f"Tool '{tool_name}' arguments must be a JSON object.")
    return ParsedToolCall(tool=tool_name.strip(), arguments=raw_args, raw=raw)


def parse_tool_calls(text: str) -> ParseResult:
    """Extract and parse structured tool-call blocks from an assistant response."""
    calls: list[ParsedToolCall] = []
    matched_spans: list[tuple[int, int]] = []

    for pattern in (_TOOL_FENCE_RE, _XML_TAG_RE):
        for match in pattern.finditer(text):
            raw_json = match.group(1).strip()
            try:
                obj = json.loads(raw_json)
                call = _normalize_candidate(obj, match.group(0))
                if call is not None:
                    calls.append(call)
                    matched_spans.append(match.span())
            except (json.JSONDecodeError, ValueError) as exc:
                return ParseResult(
                    calls=[],
                    parse_error=f"Invalid tool_call JSON: {exc}. Output valid JSON inside ```tool_call ... ```.",
                    cleaned_text=text.strip(),
                )

    # Fallback: check ```json blocks only if no explicit tool_call block was found.
    if not calls:
        for match in _JSON_FENCE_RE.finditer(text):
            raw_json = match.group(1).strip()
            try:
                obj = json.loads(raw_json)
                if isinstance(obj, dict) and ("tool" in obj or ("name" in obj and ("arguments" in obj or "args" in obj))):
                    call = _normalize_candidate(obj, match.group(0))
                    if call is not None:
                        calls.append(call)
                        matched_spans.append(match.span())
            except (json.JSONDecodeError, ValueError):
                # Ignore unrelated example JSON code blocks.
                continue

    if not matched_spans:
        return ParseResult(calls=[], cleaned_text=text.strip())

    if len(calls) > MAX_TOOL_CALLS_PER_TURN:
        return ParseResult(
            calls=[],
            parse_error=f"Too many tool calls in a single turn ({len(calls)} > {MAX_TOOL_CALLS_PER_TURN}). Batch fewer calls per step.",
            cleaned_text=text.strip(),
        )

    # Remove parsed tool blocks from visible prose while preserving reasoning text.
    pieces: list[str] = []
    cursor = 0
    for start, end in sorted(matched_spans):
        if start > cursor:
            pieces.append(text[cursor:start])
        cursor = max(cursor, end)
    if cursor < len(text):
        pieces.append(text[cursor:])

    cleaned = "\n".join(line for line in "".join(pieces).splitlines()).strip()
    return ParseResult(calls=calls, cleaned_text=cleaned)


def validate_tool_call(call: ParsedToolCall) -> str | None:
    """Validate tool existence, required arguments, and basic argument types.

    Returns ``None`` if valid, or a descriptive error string for self-correction.
    """
    defn = TOOL_DEFINITIONS.get(call.tool)
    if defn is None:
        available = ", ".join(sorted(TOOL_DEFINITIONS.keys()))
        return f"Unknown tool '{call.tool}'. Available tools: {available}."

    for req in defn.required:
        if req not in call.arguments or call.arguments[req] is None:
            return f"Tool '{call.tool}' is missing required argument '{req}'."

    type_map = {
        "string": str,
        "integer": int,
        "number": (int, float),
        "boolean": bool,
        "array": list,
    }
    for arg_name, value in call.arguments.items():
        spec = defn.parameters.get(arg_name)
        if spec is None:
            allowed_keys = ", ".join(sorted(defn.parameters.keys())) or "(none)"
            return f"Unknown argument '{arg_name}' for tool '{call.tool}'. Allowed arguments: {allowed_keys}."
        expected = spec.get("type")
        py_type = type_map.get(expected)
        if py_type is None or value is None:
            continue
        # Reject bools where int/number is expected.
        if expected in {"integer", "number"} and isinstance(value, bool):
            return f"Argument '{arg_name}' for '{call.tool}' must be {expected}, got boolean."
        if not isinstance(value, py_type):
            return f"Argument '{arg_name}' for '{call.tool}' must be {expected}, got {type(value).__name__}."
        if isinstance(value, str):
            if "\x00" in value:
                return f"Argument '{arg_name}' for '{call.tool}' contains an invalid null byte."
            if len(value) > MAX_ARG_STRING_CHARS:
                return f"Argument '{arg_name}' for '{call.tool}' exceeds maximum length ({MAX_ARG_STRING_CHARS} chars)."
            allowed_vals = _ENUM_ARGS.get((call.tool, arg_name))
            if allowed_vals is not None and value.strip().lower() not in allowed_vals:
                return f"Argument '{arg_name}' for '{call.tool}' must be one of: {', '.join(sorted(allowed_vals))}."
        bounds = _NUMERIC_BOUNDS.get((call.tool, arg_name))
        if bounds is not None and isinstance(value, (int, float)):
            lo, hi = bounds
            if value < lo or value > hi:
                return f"Argument '{arg_name}' for '{call.tool}' must be between {lo:g} and {hi:g}."

    return None
