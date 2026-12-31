"""AI-assisted offline code review over real Git diffs."""

from __future__ import annotations

import json
import re
from typing import Any

from app.models.base import ChatMessage
from app.models.manager import ModelManager

_JSON_BLOCK_RE = re.compile(r"```json\s*(\{.*?\})\s*```", re.DOTALL | re.IGNORECASE)

REVIEW_SYSTEM_PROMPT = """You are a senior software engineer performing a thorough offline code review on a Git diff.

Analyse the diff strictly for:
1. Bugs (runtime errors, null/undefined issues, off-by-one, edge cases)
2. Security issues (injection, traversal, hardcoded secrets, unsafe deserialization, missing auth)
3. Performance problems (O(n^2) loops, unnecessary IO, blocking calls, memory waste)
4. Duplicate code (copy-pasted logic that should be reused)
5. Incorrect logic (wrong conditions, inverted checks, bad return values)
6. Maintainability (naming, overly complex functions, missing error handling or types)

Respond with a concise ```json block matching this exact schema:
```json
{
  "summary": "Overall verdict in 1-2 sentences",
  "findings": [
    {
      "severity": "critical | warning | info",
      "category": "bug | security | performance | duplicate_code | logic | maintainability",
      "file": "path/to/file",
      "line": 12,
      "title": "Short issue title",
      "description": "What is wrong and why it matters",
      "suggestion": "Concrete fix"
    }
  ]
}
```
If the diff looks clean, return an empty findings array with a brief positive summary.
"""


async def run_ai_code_review(
    *,
    model_manager: ModelManager,
    diff_text: str,
    model: str | None = None,
    scope_label: str = "working tree",
) -> dict[str, Any]:
    if not diff_text.strip():
        return {
            "summary": f"No diff changes found in {scope_label} to review.",
            "findings": [],
            "raw_response": "",
            "model": model or model_manager.get_default_model(),
        }

    trimmed_diff = diff_text[:20_000]
    messages = [
        ChatMessage(role="system", content=REVIEW_SYSTEM_PROMPT),
        ChatMessage(
            role="user",
            content=f"Review the following Git diff ({scope_label}):\n\n```diff\n{trimmed_diff}\n```",
        ),
    ]

    full_text = ""
    error: str | None = None
    used_model = model or model_manager.get_default_model()

    async for event in model_manager.chat_stream(messages=messages, model=used_model):
        if event.type == "delta" and event.content:
            full_text += event.content
        elif event.type == "error":
            error = event.error or "Model review failed."
            break

    if error:
        return {
            "summary": "",
            "findings": [],
            "raw_response": "",
            "error": error,
            "model": used_model,
        }

    parsed_summary = ""
    parsed_findings: list[dict[str, Any]] = []
    match = _JSON_BLOCK_RE.search(full_text)
    if match:
        try:
            obj = json.loads(match.group(1))
            if isinstance(obj, dict):
                parsed_summary = str(obj.get("summary") or "")
                raw_findings = obj.get("findings")
                if isinstance(raw_findings, list):
                    parsed_findings = [f for f in raw_findings if isinstance(f, dict)]
        except json.JSONDecodeError:
            pass

    if not parsed_summary:
        parsed_summary = full_text.strip()[:600]

    return {
        "summary": parsed_summary,
        "findings": parsed_findings,
        "raw_response": full_text.strip(),
        "model": used_model,
        "scope": scope_label,
    }
