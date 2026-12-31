"""AI-assisted offline failure diagnosis and suggested fixes for failed test runs."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from app.models.base import ChatMessage
from app.models.manager import ModelManager

_JSON_BLOCK_RE = re.compile(r"```json\s*(\{.*?\})\s*```", re.DOTALL | re.IGNORECASE)

DEBUG_SYSTEM_PROMPT = """You are an expert offline debugging engineer inside Offline AI IDE.

Analyse the real test failure output and source snippets provided.
Identify the exact root cause and propose minimal, concrete fixes.

Respond with a ```json block matching this schema:
```json
{
  "summary": "1-2 sentence diagnosis",
  "root_cause": "Precise explanation of why the failure occurs",
  "likely_files": ["path/to/source.py"],
  "suggested_fixes": [
    {
      "file": "path/to/source.py",
      "explanation": "Why this edit fixes the issue",
      "target": "exact existing snippet to replace (optional)",
      "replacement": "replacement code (optional)"
    }
  ],
  "verification_command": "command to re-run and verify"
}
```
Never claim the fix is already applied or that tests already passed.
"""


def _read_snippets(workspace_root: Path, rel_paths: list[str], max_files: int = 4, max_chars: int = 2_400) -> str:
    root = workspace_root.resolve()
    parts: list[str] = []
    for rel in rel_paths[:max_files]:
        target = (root / rel).resolve()
        try:
            target.relative_to(root)
        except ValueError:
            continue
        if not target.is_file():
            continue
        try:
            text = target.read_text(encoding="utf-8", errors="replace")[:max_chars]
        except OSError:
            continue
        parts.append(f"### {rel}\n```\n{text}\n```")
    return "\n\n".join(parts) or "(no source snippets located)"


async def analyze_test_failure(
    *,
    model_manager: ModelManager,
    run_record: dict[str, Any],
    workspace_root: Path,
    model: str | None = None,
) -> dict[str, Any]:
    """Use the local Ollama model to diagnose a failed test run with real snippets."""
    located = list(run_record.get("located_files") or [])
    failures = list(run_record.get("failures") or [])

    if run_record.get("status") == "passed":
        return {
            "run_id": run_record.get("run_id"),
            "summary": "This test run passed; no failure analysis is needed.",
            "root_cause": "",
            "likely_files": located,
            "suggested_fixes": [],
            "verification_command": run_record.get("command") or "",
            "raw_response": "",
            "model": model or model_manager.get_default_model(),
        }

    snippets = _read_snippets(workspace_root, located)
    failure_lines = json.dumps(failures[:12], indent=2)
    raw_tail = ((run_record.get("stdout") or "") + "\n" + (run_record.get("stderr") or ""))[-6_000:]

    user_prompt = (
        f"Framework: {run_record.get('framework')}\n"
        f"Command: {run_record.get('command')}\n"
        f"Exit code: {run_record.get('exit_code')}\n"
        f"Summary: {run_record.get('summary')}\n\n"
        f"## Parsed Failures\n```json\n{failure_lines}\n```\n\n"
        f"## Raw Output Excerpt\n```text\n{raw_tail}\n```\n\n"
        f"## Located Source Files\n{snippets}\n"
    )

    used_model = model or model_manager.get_default_model()
    messages = [
        ChatMessage(role="system", content=DEBUG_SYSTEM_PROMPT),
        ChatMessage(role="user", content=user_prompt),
    ]

    full_text = ""
    error: str | None = None
    async for event in model_manager.chat_stream(messages=messages, model=used_model):
        if event.type == "delta" and event.content:
            full_text += event.content
        elif event.type == "error":
            error = event.error or "Model analysis failed."
            break

    if error:
        return {
            "run_id": run_record.get("run_id"),
            "summary": "",
            "root_cause": "",
            "likely_files": located,
            "suggested_fixes": [],
            "verification_command": run_record.get("command") or "",
            "raw_response": "",
            "model": used_model,
            "error": error,
        }

    summary = ""
    root_cause = ""
    likely_files = located
    suggested_fixes: list[dict[str, Any]] = []
    verification_command = str(run_record.get("command") or "")

    match = _JSON_BLOCK_RE.search(full_text)
    if match:
        try:
            obj = json.loads(match.group(1))
            if isinstance(obj, dict):
                summary = str(obj.get("summary") or "")
                root_cause = str(obj.get("root_cause") or "")
                if isinstance(obj.get("likely_files"), list):
                    likely_files = [str(p) for p in obj["likely_files"] if p]
                if isinstance(obj.get("suggested_fixes"), list):
                    suggested_fixes = [f for f in obj["suggested_fixes"] if isinstance(f, dict)]
                if obj.get("verification_command"):
                    verification_command = str(obj["verification_command"])
        except json.JSONDecodeError:
            pass

    if not summary:
        summary = full_text.strip()[:600]

    return {
        "run_id": run_record.get("run_id"),
        "summary": summary,
        "root_cause": root_cause,
        "likely_files": likely_files,
        "suggested_fixes": suggested_fixes,
        "verification_command": verification_command,
        "raw_response": full_text.strip(),
        "model": used_model,
    }
