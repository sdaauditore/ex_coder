"""Autonomous AI agent orchestration engine with Ask, Plan, and Agent modes."""

from __future__ import annotations

import asyncio
import difflib
import json
import uuid
from collections.abc import AsyncIterator
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal

from app.agent.context import build_architecture_summary
from app.agent.parser import parse_tool_calls, validate_tool_call
from app.agent.plan import ExecutionPlan, parse_execution_plan
from app.agent.risk import classify_command_risk, classify_python_risk
from app.agent.tools import (
    TOOL_DEFINITIONS,
    AgentToolExecutor,
    ToolResult,
    get_tool_catalog,
)
from app.models.base import ChatMessage
from app.models.manager import ModelManager
from app.tools.filesystem import FilesystemWorkspaceService
from app.tools.terminal import TerminalProcessManager

OperatingMode = Literal["ask", "plan", "agent"]
RunStatus = Literal[
    "running",
    "paused",
    "awaiting_plan_approval",
    "awaiting_approval",
    "completed",
    "cancelled",
    "interrupted",
    "max_iterations",
    "error",
]
RUNS_HISTORY_SETTING_KEY = "agent.runs_history"
ApprovalDecision = Literal["approve", "approve_run", "deny"]

READ_ONLY_TOOLS = frozenset(
    {"list_directory", "read_file", "search_files", "search_code", "inspect_git"}
)

DEFAULT_MAX_ITERATIONS = 12
MAX_ALLOWED_ITERATIONS = 30
MAX_STORED_RUNS = 25


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _tools_for_mode(mode: OperatingMode) -> list[dict[str, Any]]:
    catalog = get_tool_catalog()
    if mode in {"ask", "plan"}:
        return [t for t in catalog if t["name"] in READ_ONLY_TOOLS]
    return catalog


def _build_mode_system_prompt(mode: OperatingMode, fs_service: FilesystemWorkspaceService) -> str:
    tool_docs = json.dumps(_tools_for_mode(mode), indent=2)
    arch = build_architecture_summary(fs_service, max_chars=1_600) or "(no active workspace)"

    if mode == "ask":
        mode_block = """## Operating Mode: ASK (Strict Read-Only)
- You may ONLY inspect the project using read-only tools (`list_directory`, `read_file`, `search_files`, `search_code`, `inspect_git`).
- You MUST NOT modify files, create files, delete files, or execute commands.
- Provide clear explanations, code analysis, and programming guidance grounded in the real files you inspect."""
    elif mode == "plan":
        mode_block = """## Operating Mode: PLAN (Read-Only Analysis -> Approval)
- First, inspect relevant project files using read-only tools (`list_directory`, `read_file`, `search_files`, `search_code`, `inspect_git`).
- Do NOT modify files or run commands in PLAN mode.
- When you have enough context, output a clear structured plan inside a ```plan fenced JSON block:

```plan
{
  "summary": "Brief summary of the approach",
  "scope_estimate": "small | medium | large (e.g. 2 files, ~40 lines)",
  "affected_files": ["path/to/file.py"],
  "steps": [
    {"id": 1, "title": "Short step title", "detail": "What will change", "target_files": ["path/to/file.py"]}
  ],
  "risks": ["Any risk or edge case"],
  "verification": "How the change will be tested"
}
```
- The system will pause and wait for the user to approve the plan before executing any changes."""
    else:
        mode_block = """## Operating Mode: AGENT (Autonomous Execution)
- You solve development tasks step-by-step by invoking real workspace tools, inspecting real outputs, recovering from errors, and verifying your work with tests or execution.
- Prefer `edit_file` for surgical edits and `create_file` for new files.
- Debugging & testing workflow:
  1. Run relevant tests with `run_tests` (`auto`, `pytest`, `unittest`, `npm`, `typescript`, `php`, `phpunit`, `sql`).
  2. When tests fail, inspect the structured failures and `located_files` using `read_file`.
  3. Diagnose the root cause carefully before editing.
  4. Apply minimal fixes with `edit_file`.
  5. Re-run `run_tests` passing `previous_run_id` to confirm whether the failure is RESOLVED.
  6. Never claim tests passed unless `run_tests` actually returned `status: passed` and `exit_code: 0`.
- When executing an approved plan, work through the steps sequentially and verify results before presenting a final summary with NO `tool_call` block."""

    return f"""You are an offline AI coding assistant running inside Offline AI IDE.

{mode_block}

## Workspace Structure
```text
{arch}
```

## Available Tools for This Mode
```json
{tool_docs}
```

## Tool-Calling Protocol
To call a tool, output ONE or more fenced `tool_call` blocks containing valid JSON:

```tool_call
{{"tool": "read_file", "arguments": {{"path": "README.md"}}}}
```

Rules:
1. Only invoke tools listed above with valid JSON arguments.
2. Never pretend a tool succeeded; wait for the real tool observation.
3. If a tool returns an error, diagnose and recover cleanly.
"""


@dataclass
class AgentToolLog:
    call_id: str
    iteration: int
    tool: str
    arguments: dict[str, Any]
    status: Literal["pending_approval", "running", "ok", "error", "denied"]
    output: str = ""
    error: str | None = None
    duration_ms: int = 0
    timestamp: str = field(default_factory=_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class PendingApproval:
    approval_id: str
    tool: str
    risk: str
    always_confirm: bool
    arguments: dict[str, Any]
    future: asyncio.Future[ApprovalDecision]
    risk_reason: str | None = None
    proposed_diff: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "approval_id": self.approval_id,
            "tool": self.tool,
            "risk": self.risk,
            "always_confirm": self.always_confirm,
            "risk_reason": self.risk_reason,
            "proposed_diff": self.proposed_diff,
            "arguments": self.arguments,
        }


@dataclass
class AgentRun:
    run_id: str
    task: str
    mode: OperatingMode
    model: str | None
    max_iterations: int
    auto_approve_for_run: bool = False
    status: RunStatus = "running"
    iteration: int = 0
    final_message: str = ""
    error: str | None = None
    plan: ExecutionPlan | None = None
    current_step_index: int | None = None
    files_inspected: list[str] = field(default_factory=list)
    files_modified: list[str] = field(default_factory=list)
    commands_executed: list[dict[str, Any]] = field(default_factory=list)
    test_results: list[dict[str, Any]] = field(default_factory=list)
    errors_encountered: list[str] = field(default_factory=list)
    tool_logs: list[AgentToolLog] = field(default_factory=list)
    created_at: str = field(default_factory=_now_iso)
    updated_at: str = field(default_factory=_now_iso)
    cancel_event: asyncio.Event = field(default_factory=asyncio.Event, repr=False)
    pause_event: asyncio.Event = field(default_factory=asyncio.Event, repr=False)
    pending_approval: PendingApproval | None = field(default=None, repr=False)
    plan_decision_future: asyncio.Future[bool] | None = field(default=None, repr=False)
    active_tool_task: asyncio.Task[Any] | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        # Set means NOT paused (running freely).
        self.pause_event.set()

    def telemetry_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "status": self.status,
            "iteration": self.iteration,
            "max_iterations": self.max_iterations,
            "plan": self.plan.to_dict() if self.plan else None,
            "current_step_index": self.current_step_index,
            "files_inspected": list(self.files_inspected),
            "files_modified": list(self.files_modified),
            "commands_executed": list(self.commands_executed),
            "test_results": list(self.test_results),
            "errors_encountered": list(self.errors_encountered),
        }

    def to_dict(self, *, include_logs: bool = True) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "run_id": self.run_id,
            "task": self.task,
            "mode": self.mode,
            "model": self.model,
            "max_iterations": self.max_iterations,
            "auto_approve_for_run": self.auto_approve_for_run,
            "status": self.status,
            "iteration": self.iteration,
            "final_message": self.final_message,
            "error": self.error,
            "pending_approval": self.pending_approval.to_dict() if self.pending_approval else None,
            "telemetry": self.telemetry_dict(),
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }
        if include_logs:
            payload["tool_logs"] = [log.to_dict() for log in self.tool_logs]
        return payload


class AgentRunManager:
    """Coordinates Ask, Plan, and Agent runs with Pause/Resume/Cancel and approval gates."""

    def __init__(
        self,
        model_manager: ModelManager,
        fs_service: FilesystemWorkspaceService,
        terminal_manager: TerminalProcessManager,
        memory_store: Any | None = None,
        project_indexer: Any | None = None,
        git_service: Any | None = None,
        testing_service: Any | None = None,
        *,
        database: Any | None = None,
        policy_manager: Any | None = None,
        audit_logger: Any | None = None,
    ) -> None:
        self._models = model_manager
        self._fs = fs_service
        self._executor = AgentToolExecutor(fs_service, terminal_manager, testing_service=testing_service)
        self._memory = memory_store
        self._indexer = project_indexer
        self._git = git_service
        self._testing = testing_service
        self._db = database
        self._policy = policy_manager
        self._audit = audit_logger
        self._runs: dict[str, AgentRun] = {}
        self._active_mutating_runs: dict[str, int] = {}
        self._recover_interrupted_sessions()

    def _recover_interrupted_sessions(self) -> None:
        """Mark any leftover in-flight runs from a previous crash/restart as interrupted."""
        if self._db is None:
            return
        try:
            raw = self._db.get_setting(RUNS_HISTORY_SETTING_KEY, default=[])
            if not isinstance(raw, list):
                return
            changed = False
            for item in raw[:MAX_STORED_RUNS]:
                if not isinstance(item, dict) or not item.get("run_id"):
                    continue
                status = str(item.get("status") or "error")
                if status in {"running", "paused", "awaiting_approval", "awaiting_plan_approval"}:
                    status = "interrupted"
                    item["status"] = "interrupted"
                    item["error"] = "Run was interrupted by backend restart or crash."
                    changed = True
                run = AgentRun(
                    run_id=str(item["run_id"]),
                    task=str(item.get("task") or ""),
                    mode=item.get("mode") if item.get("mode") in {"ask", "plan", "agent"} else "agent",
                    model=item.get("model"),
                    max_iterations=int(item.get("max_iterations") or DEFAULT_MAX_ITERATIONS),
                    status=status,  # type: ignore[arg-type]
                    iteration=int(item.get("iteration") or 0),
                    final_message=str(item.get("final_message") or ""),
                    error=item.get("error"),
                    created_at=str(item.get("created_at") or _now_iso()),
                    updated_at=str(item.get("updated_at") or _now_iso()),
                )
                self._runs[run.run_id] = run
            if changed:
                self._db.set_setting(RUNS_HISTORY_SETTING_KEY, raw[:MAX_STORED_RUNS])
                if self._audit is not None:
                    self._audit.record(
                        "session_recovered",
                        severity="warn",
                        message="Marked interrupted in-flight agent run(s) from prior session.",
                        actor="agent_manager",
                    )
        except Exception:
            pass

    def _persist_run(self, run: AgentRun) -> None:
        if self._db is None:
            return
        try:
            runs = sorted(self._runs.values(), key=lambda r: r.created_at, reverse=True)[:MAX_STORED_RUNS]
            self._db.set_setting(RUNS_HISTORY_SETTING_KEY, [r.to_dict(include_logs=False) for r in runs])
        except Exception:
            pass

    def _audit_event(self, event: str, message: str, *, severity: str = "info", target: str | None = None, metadata: dict[str, Any] | None = None) -> None:
        if self._audit is not None:
            self._audit.record(event, severity=severity, message=message, actor="agent", target=target, metadata=metadata)

    def _get_policy(self) -> dict[str, Any]:
        if self._policy is not None:
            return self._policy.get_policy()
        return {
            "approval_policy": "standard",
            "allow_shell_execution": True,
            "allow_python_execution": True,
            "max_command_timeout_seconds": 120,
            "max_concurrent_agent_runs": 1,
            "block_destructive_without_confirm": True,
        }

    def _build_proposed_diff(self, tool_name: str, args: dict[str, Any]) -> str | None:
        try:
            path = str(args.get("path") or "")
            if not path:
                return None
            if tool_name == "create_file":
                new_lines = str(args.get("content") or "").splitlines(keepends=True)
                diff = difflib.unified_diff([], new_lines, fromfile="/dev/null", tofile=f"b/{path}")
                return "".join(diff)[:6_000] or None
            if tool_name == "write_file":
                old_text = ""
                try:
                    old_text = self._fs.read_file(path)["content"]
                except Exception:
                    pass
                diff = difflib.unified_diff(
                    old_text.splitlines(keepends=True),
                    str(args.get("content") or "").splitlines(keepends=True),
                    fromfile=f"a/{path}",
                    tofile=f"b/{path}",
                )
                return "".join(diff)[:6_000] or None
            if tool_name == "edit_file":
                old_text = self._fs.read_file(path)["content"]
                target = str(args.get("target") or "")
                replacement = str(args.get("replacement") or "")
                if target and old_text.count(target) == 1:
                    new_text = old_text.replace(target, replacement, 1)
                    diff = difflib.unified_diff(
                        old_text.splitlines(keepends=True),
                        new_text.splitlines(keepends=True),
                        fromfile=f"a/{path}",
                        tofile=f"b/{path}",
                    )
                    return "".join(diff)[:6_000] or None
        except Exception:
            return None
        return None

    def list_runs(self) -> list[dict[str, Any]]:
        runs = sorted(self._runs.values(), key=lambda r: r.created_at, reverse=True)
        return [r.to_dict(include_logs=True) for r in runs]

    def get_run(self, run_id: str) -> AgentRun:
        run = self._runs.get(run_id)
        if run is None:
            raise KeyError(f"Agent run not found: {run_id}")
        return run

    def pause_run(self, run_id: str) -> dict[str, Any]:
        run = self.get_run(run_id)
        run.pause_event.clear()
        if run.status == "running":
            run.status = "paused"
        run.updated_at = _now_iso()
        return {"run_id": run_id, "status": run.status}

    def resume_run(self, run_id: str) -> dict[str, Any]:
        run = self.get_run(run_id)
        run.pause_event.set()
        if run.status == "paused":
            run.status = "running"
        run.updated_at = _now_iso()
        return {"run_id": run_id, "status": run.status}

    def approve_plan(self, run_id: str, *, execute: bool = True) -> dict[str, Any]:
        run = self.get_run(run_id)
        fut = run.plan_decision_future
        if fut is None or fut.done():
            raise ValueError("No plan is currently awaiting approval for this run.")
        if execute and run.plan:
            run.plan.approved = True
        fut.set_result(execute)
        run.updated_at = _now_iso()
        return {"run_id": run_id, "approved": execute}

    def resolve_approval(self, run_id: str, approval_id: str, decision: ApprovalDecision) -> dict[str, Any]:
        run = self.get_run(run_id)
        pending = run.pending_approval
        if pending is None or pending.approval_id != approval_id:
            raise ValueError("No matching pending approval request for this run.")
        if decision == "approve_run" and not pending.always_confirm:
            run.auto_approve_for_run = True
        if not pending.future.done():
            pending.future.set_result(decision)
        run.updated_at = _now_iso()
        return {"run_id": run_id, "approval_id": approval_id, "decision": decision}

    def cancel_run(self, run_id: str) -> dict[str, Any]:
        run = self.get_run(run_id)
        run.cancel_event.set()
        run.pause_event.set()  # Unblock pause wait immediately.
        if run.active_tool_task and not run.active_tool_task.done():
            run.active_tool_task.cancel()
        if run.pending_approval and not run.pending_approval.future.done():
            run.pending_approval.future.set_result("deny")
        if run.plan_decision_future and not run.plan_decision_future.done():
            run.plan_decision_future.set_result(False)
        if run.status in {"running", "paused", "awaiting_approval", "awaiting_plan_approval"}:
            run.status = "cancelled"
        run.updated_at = _now_iso()
        self._persist_run(run)
        self._audit_event("agent_run_cancelled", f"Agent run {run_id} cancelled.", severity="info", target=run_id)
        return {"run_id": run_id, "status": run.status}

    async def _wait_if_paused(self, run: AgentRun) -> AsyncIterator[dict[str, Any]]:
        if run.pause_event.is_set() or run.cancel_event.is_set():
            return
        run.status = "paused"
        yield {"type": "paused", "run_id": run.run_id, "iteration": run.iteration}
        yield {"type": "telemetry_update", "run_id": run.run_id, "telemetry": run.telemetry_dict()}
        await run.pause_event.wait()
        if not run.cancel_event.is_set():
            run.status = "running"
            yield {"type": "resumed", "run_id": run.run_id, "iteration": run.iteration}
            yield {"type": "telemetry_update", "run_id": run.run_id, "telemetry": run.telemetry_dict()}

    def _record_telemetry(self, run: AgentRun, tool_name: str, args: dict[str, Any], result: ToolResult) -> None:
        if tool_name == "read_file":
            p = str(args.get("path") or "")
            if p and p not in run.files_inspected:
                run.files_inspected.append(p)
        elif tool_name in {"write_file", "create_file", "edit_file", "delete_file"} and result.ok:
            p = str(args.get("path") or "")
            if p and p not in run.files_modified:
                run.files_modified.append(p)
        elif tool_name in {"execute_terminal", "execute_python"}:
            summary = str(args.get("command") or args.get("script_path") or "<inline python>")
            run.commands_executed.append(
                {
                    "tool": tool_name,
                    "command": summary[:160],
                    "ok": result.ok,
                    "exit_code": result.data.get("exit_code"),
                    "duration_ms": result.duration_ms,
                }
            )
        elif tool_name == "run_tests":
            summary_str = str(
                result.data.get("summary")
                or (result.output.splitlines()[-2] if len(result.output.splitlines()) >= 2 else result.output[:120])
            )
            run.test_results.append(
                {
                    "run_id": result.data.get("run_id"),
                    "framework": result.data.get("framework", args.get("framework", "auto")),
                    "target": args.get("target") or "",
                    "status": result.data.get("status", "passed" if result.ok else "failed"),
                    "ok": result.ok,
                    "exit_code": result.data.get("exit_code"),
                    "duration_ms": result.duration_ms,
                    "passed_count": result.data.get("passed_count"),
                    "failed_count": result.data.get("failed_count"),
                    "located_files": result.data.get("located_files") or [],
                    "resolved": result.data.get("resolved"),
                    "summary": summary_str,
                }
            )

        if not result.ok and result.error:
            run.errors_encountered.append(f"{tool_name}: {result.error[:240]}")

    def _advance_plan_step(self, run: AgentRun) -> None:
        if not run.plan or not run.plan.steps:
            return
        if run.current_step_index is None:
            run.current_step_index = 0
            run.plan.steps[0].status = "in_progress"
            return
        # Mark current step done only when advancing after modifications/tests.
        idx = run.current_step_index
        if idx < len(run.plan.steps) - 1:
            run.plan.steps[idx].status = "done"
            run.current_step_index = idx + 1
            run.plan.steps[idx + 1].status = "in_progress"

    async def execute_run(
        self,
        *,
        task: str,
        mode: OperatingMode = "agent",
        model: str | None = None,
        max_iterations: int = DEFAULT_MAX_ITERATIONS,
        auto_approve: bool = False,
    ) -> AsyncIterator[dict[str, Any]]:
        clean_task = task.strip()
        if not clean_task:
            yield {"type": "error", "error": "Task description cannot be empty."}
            return

        ws_root_check = self._fs.get_active_workspace_root()
        if ws_root_check is None:
            yield {
                "type": "error",
                "error": "No active workspace directory is open. Open a project folder before starting.",
            }
            return

        policy = self._get_policy()
        ws_key = str(ws_root_check.resolve())
        max_conc = int(policy.get("max_concurrent_agent_runs", 1))
        tracks_mutation = mode in {"agent", "plan"}
        if tracks_mutation and self._active_mutating_runs.get(ws_key, 0) >= max_conc:
            msg = (
                f"Another active agent run is already operating on this workspace "
                f"(limit={max_conc}). Wait for it to complete or cancel it first."
            )
            self._audit_event("agent_concurrency_blocked", msg, severity="warn", target=ws_key)
            yield {"type": "error", "error": msg}
            return

        resolved_model = (model or "").strip() or self._models.get_default_model()
        if not resolved_model:
            yield {
                "type": "error",
                "error": "No local model selected. Open Model Management to select an installed Ollama model.",
            }
            return

        run_id = f"run-{uuid.uuid4().hex[:8]}"
        capped_iters = max(1, min(MAX_ALLOWED_ITERATIONS, int(max_iterations)))
        run = AgentRun(
            run_id=run_id,
            task=clean_task,
            mode=mode,
            model=resolved_model,
            max_iterations=capped_iters,
            auto_approve_for_run=(False if policy.get("approval_policy") == "strict" else auto_approve),
        )
        self._runs[run_id] = run
        if tracks_mutation:
            self._active_mutating_runs[ws_key] = self._active_mutating_runs.get(ws_key, 0) + 1
        self._persist_run(run)
        self._audit_event("agent_run_started", f"Started {mode} run: {clean_task[:120]}", target=run_id)
        if len(self._runs) > MAX_STORED_RUNS:
            oldest = sorted(self._runs.values(), key=lambda r: r.created_at)
            for item in oldest[: len(self._runs) - MAX_STORED_RUNS]:
                if item.status not in {"running", "paused", "awaiting_approval", "awaiting_plan_approval"}:
                    self._runs.pop(item.run_id, None)

        yield {
            "type": "run_started",
            "run_id": run.run_id,
            "task": run.task,
            "mode": run.mode,
            "model": resolved_model,
            "max_iterations": capped_iters,
            "auto_approve_for_run": auto_approve,
        }
        yield {"type": "telemetry_update", "run_id": run.run_id, "telemetry": run.telemetry_dict()}

        system_content = _build_mode_system_prompt(mode, self._fs)
        ws_root = self._fs.get_active_workspace_root()
        if self._memory is not None and ws_root is not None:
            try:
                mem_block, _ = self._memory.retrieve_relevant_context(ws_root, clean_task, max_chars=2_500)
                if mem_block:
                    system_content += f"\n\n## Persistent Project Memory\n{mem_block}\n"
            except Exception:
                pass
        if self._indexer is not None and ws_root is not None:
            try:
                from app.agent.context import extract_search_terms
                sym_lines: list[str] = []
                for term in extract_search_terms(clean_task, max_terms=4):
                    hits = self._indexer.search_index(ws_root, term, limit=5).get("symbols", [])
                    for sym in hits:
                        line = f"- `{sym['kind']} {sym['name']}` at `{sym['path']}:{sym['line']}`"
                        if line not in sym_lines:
                            sym_lines.append(line)
                if sym_lines:
                    system_content += "\n\n## Indexed Symbol Matches\n" + "\n".join(sym_lines[:15]) + "\n"
            except Exception:
                pass

        checkpoint_taken = False
        messages: list[ChatMessage] = [
            ChatMessage(role="system", content=system_content),
            ChatMessage(role="user", content=f"Task:\n{clean_task}"),
        ]

        try:
            iteration = 0
            while iteration < capped_iters:
                async for pe in self._wait_if_paused(run):
                    yield pe
                if run.cancel_event.is_set():
                    run.status = "cancelled"
                    yield self._finish_event(run, "Run cancelled by user.")
                    return

                iteration += 1
                run.iteration = iteration
                run.status = "running"
                run.updated_at = _now_iso()
                yield {
                    "type": "iteration_start",
                    "run_id": run.run_id,
                    "iteration": iteration,
                    "max_iterations": capped_iters,
                    "mode": run.mode,
                }

                assistant_text = ""
                stream_error: str | None = None
                async for event in self._models.chat_stream(messages=messages, model=resolved_model):
                    if run.cancel_event.is_set():
                        run.status = "cancelled"
                        yield self._finish_event(run, "Run cancelled by user.")
                        return
                    if event.type == "delta" and event.content:
                        assistant_text += event.content
                        yield {
                            "type": "agent_delta",
                            "run_id": run.run_id,
                            "iteration": iteration,
                            "content": event.content,
                        }
                    elif event.type == "error":
                        stream_error = event.error or "Model error."
                        break

                if stream_error:
                    run.status = "error"
                    run.error = stream_error
                    run.errors_encountered.append(stream_error)
                    yield {"type": "error", "run_id": run.run_id, "error": stream_error}
                    yield {"type": "telemetry_update", "run_id": run.run_id, "telemetry": run.telemetry_dict()}
                    yield self._finish_event(run, "")
                    return

                if not assistant_text.strip():
                    run.status = "error"
                    run.error = "Model returned an empty response."
                    run.errors_encountered.append(run.error)
                    yield {"type": "error", "run_id": run.run_id, "error": run.error}
                    yield self._finish_event(run, "")
                    return

                messages.append(ChatMessage(role="assistant", content=assistant_text))

                parsed = parse_tool_calls(assistant_text)
                if parsed.parse_error:
                    run.errors_encountered.append(f"parser: {parsed.parse_error}")
                    yield {
                        "type": "agent_parse_error",
                        "run_id": run.run_id,
                        "iteration": iteration,
                        "error": parsed.parse_error,
                    }
                    messages.append(
                        ChatMessage(
                            role="user",
                            content=f"Tool call parsing failed: {parsed.parse_error}\nRetry with valid JSON inside ```tool_call ... ```.",
                        )
                    )
                    continue

                if not parsed.calls:
                    # In PLAN mode, capture the structured plan and wait for user approval!
                    if run.mode == "plan":
                        plan = parse_execution_plan(assistant_text)
                        run.plan = plan
                        run.status = "awaiting_plan_approval"
                        loop = asyncio.get_running_loop()
                        fut: asyncio.Future[bool] = loop.create_future()
                        run.plan_decision_future = fut

                        yield {
                            "type": "plan_ready",
                            "run_id": run.run_id,
                            "plan": plan.to_dict(),
                        }
                        yield {"type": "telemetry_update", "run_id": run.run_id, "telemetry": run.telemetry_dict()}

                        approved = await fut
                        run.plan_decision_future = None

                        if run.cancel_event.is_set() or not approved:
                            run.status = "cancelled"
                            yield self._finish_event(run, "Plan was rejected or cancelled by user.")
                            return

                        # Transition seamlessly into AGENT mode to execute the approved plan!
                        run.mode = "agent"
                        run.status = "running"
                        plan.approved = True
                        if plan.steps:
                            run.current_step_index = 0
                            plan.steps[0].status = "in_progress"
                        messages[0] = ChatMessage(
                            role="system",
                            content=_build_mode_system_prompt("agent", self._fs),
                        )
                        messages.append(
                            ChatMessage(
                                role="user",
                                content=(
                                    "The user APPROVED the plan. Execute it step-by-step now using AGENT tools "
                                    "and verify with tests or execution.\n\nApproved Plan:\n"
                                    + json.dumps(plan.to_dict(), indent=2)
                                ),
                            )
                        )
                        yield {"type": "plan_approved", "run_id": run.run_id, "mode": "agent"}
                        yield {"type": "telemetry_update", "run_id": run.run_id, "telemetry": run.telemetry_dict()}
                        continue

                    # Mark any remaining plan steps done on final Agent completion.
                    if run.plan:
                        for step in run.plan.steps:
                            if step.status in {"pending", "in_progress"}:
                                step.status = "done"
                        run.current_step_index = len(run.plan.steps) - 1 if run.plan.steps else None
                    run.status = "completed"
                    run.final_message = parsed.cleaned_text or assistant_text.strip()
                    if (
                        self._memory is not None
                        and run.mode == "agent"
                        and run.files_modified
                        and ws_root is not None
                    ):
                        try:
                            self._memory.add_entry(
                                ws_root,
                                category="completed_task",
                                title=clean_task[:100],
                                content=f"Modified: {', '.join(run.files_modified)}. {run.final_message[:300]}",
                                source="agent",
                            )
                        except Exception:
                            pass
                    yield {"type": "telemetry_update", "run_id": run.run_id, "telemetry": run.telemetry_dict()}
                    yield self._finish_event(run, run.final_message)
                    return

                observations: list[str] = []
                for call in parsed.calls:
                    async for pe in self._wait_if_paused(run):
                        yield pe
                    if run.cancel_event.is_set():
                        run.status = "cancelled"
                        yield self._finish_event(run, "Run cancelled by user.")
                        return

                    call_id = f"call-{uuid.uuid4().hex[:6]}"
                    validation_err = validate_tool_call(call)
                    if validation_err:
                        run.errors_encountered.append(f"{call.tool}: {validation_err}")
                        log = AgentToolLog(
                            call_id=call_id,
                            iteration=iteration,
                            tool=call.tool,
                            arguments=call.arguments,
                            status="error",
                            error=validation_err,
                        )
                        run.tool_logs.append(log)
                        yield {"type": "tool_result", "run_id": run.run_id, "log": log.to_dict()}
                        observations.append(f"Tool `{call.tool}` failed validation: {validation_err}")
                        continue

                    # Enforce strict read-only boundary in ASK and PLAN modes!
                    if run.mode in {"ask", "plan"} and call.tool not in READ_ONLY_TOOLS:
                        mode_err = (
                            f"Tool '{call.tool}' is disabled in {run.mode.upper()} mode. "
                            "Only read-only inspection tools are allowed."
                        )
                        run.errors_encountered.append(mode_err)
                        log = AgentToolLog(
                            call_id=call_id,
                            iteration=iteration,
                            tool=call.tool,
                            arguments=call.arguments,
                            status="denied",
                            error=mode_err,
                        )
                        run.tool_logs.append(log)
                        yield {"type": "tool_result", "run_id": run.run_id, "log": log.to_dict()}
                        yield {"type": "telemetry_update", "run_id": run.run_id, "telemetry": run.telemetry_dict()}
                        observations.append(mode_err)
                        continue

                    defn = TOOL_DEFINITIONS[call.tool]
                    risk_level = defn.risk
                    always_confirm = defn.always_confirm
                    risk_reason: str | None = None
                    active_policy = self._get_policy()

                    # Policy kill-switches for shell and Python execution
                    if call.tool == "execute_terminal" and not active_policy.get("allow_shell_execution", True):
                        block_msg = "Shell execution is disabled by the active security policy."
                        self._audit_event("command_blocked", block_msg, severity="warn", target=str(call.arguments.get("command") or "")[:200])
                        log = AgentToolLog(call_id=call_id, iteration=iteration, tool=call.tool, arguments=call.arguments, status="denied", error=block_msg)
                        run.tool_logs.append(log)
                        yield {"type": "tool_result", "run_id": run.run_id, "log": log.to_dict()}
                        observations.append(block_msg)
                        continue
                    if call.tool == "execute_python" and not active_policy.get("allow_python_execution", True):
                        block_msg = "Python execution is disabled by the active security policy."
                        self._audit_event("command_blocked", block_msg, severity="warn", target="execute_python")
                        log = AgentToolLog(call_id=call_id, iteration=iteration, tool=call.tool, arguments=call.arguments, status="denied", error=block_msg)
                        run.tool_logs.append(log)
                        yield {"type": "tool_result", "run_id": run.run_id, "log": log.to_dict()}
                        observations.append(block_msg)
                        continue

                    # Clamp execution timeout to security policy ceiling
                    if call.tool in {"execute_terminal", "execute_python", "run_tests"}:
                        max_to = float(active_policy.get("max_command_timeout_seconds", 120))
                        req_to = float(call.arguments.get("timeout_seconds") or max_to)
                        call.arguments["timeout_seconds"] = min(req_to, max_to)

                    if call.tool == "execute_terminal":
                        cmd_risk, cmd_always, cmd_reason = classify_command_risk(
                            str(call.arguments.get("command") or "")
                        )
                        if cmd_risk == "high":
                            risk_level = "high"
                            always_confirm = cmd_always
                            risk_reason = cmd_reason
                            self._audit_event(
                                "command_high_risk",
                                f"Flagged high-risk command for confirmation: {cmd_reason}",
                                severity="high",
                                target=str(call.arguments.get("command") or "")[:200],
                            )
                    elif call.tool == "execute_python":
                        py_code = str(call.arguments.get("code") or "")
                        py_risk, py_always, py_reason = classify_python_risk(py_code)
                        if py_risk == "high":
                            risk_level = "high"
                            always_confirm = py_always
                            risk_reason = py_reason
                            self._audit_event(
                                "python_high_risk",
                                f"Flagged high-risk Python execution for confirmation: {py_reason}",
                                severity="high",
                                target=py_code[:200],
                            )

                    policy_mode = str(active_policy.get("approval_policy") or "standard")
                    if policy_mode == "strict":
                        needs_approval = always_confirm or defn.requires_approval
                    elif policy_mode == "workspace_only":
                        # Safe in-workspace edits can auto-run; destructive/high-risk/commands STILL confirm.
                        needs_approval = always_confirm or risk_level == "high" or call.tool in {"execute_terminal", "execute_python", "delete_file"}
                    else:
                        needs_approval = always_confirm or (
                            defn.requires_approval and not run.auto_approve_for_run
                        )

                    if needs_approval:
                        approval_id = f"appr-{uuid.uuid4().hex[:6]}"
                        loop = asyncio.get_running_loop()
                        fut: asyncio.Future[ApprovalDecision] = loop.create_future()
                        proposed_diff = self._build_proposed_diff(call.tool, call.arguments)
                        pending = PendingApproval(
                            approval_id=approval_id,
                            tool=call.tool,
                            risk=risk_level,
                            always_confirm=always_confirm,
                            risk_reason=risk_reason,
                            proposed_diff=proposed_diff,
                            arguments=call.arguments,
                            future=fut,
                        )
                        run.pending_approval = pending
                        run.status = "awaiting_approval"
                        log = AgentToolLog(
                            call_id=call_id,
                            iteration=iteration,
                            tool=call.tool,
                            arguments=call.arguments,
                            status="pending_approval",
                        )
                        run.tool_logs.append(log)
                        yield {
                            "type": "approval_required",
                            "run_id": run.run_id,
                            "iteration": iteration,
                            "call_id": call_id,
                            "approval": pending.to_dict(),
                        }

                        decision = await fut
                        run.pending_approval = None
                        run.status = "running"

                        if run.cancel_event.is_set():
                            log.status = "denied"
                            log.error = "Run cancelled while awaiting approval."
                            run.status = "cancelled"
                            yield self._finish_event(run, "Run cancelled by user.")
                            return

                        if decision == "deny":
                            log.status = "denied"
                            log.error = "User denied permission to run this tool."
                            self._audit_event(
                                "destructive_denied" if always_confirm else "approval_denied",
                                f"User denied tool '{call.tool}' ({risk_level}).",
                                severity="warn" if always_confirm else "info",
                                target=str(call.arguments.get("path") or call.arguments.get("command") or call.tool)[:200],
                            )
                            yield {"type": "tool_result", "run_id": run.run_id, "log": log.to_dict()}
                            observations.append(
                                f"Tool `{call.tool}` was DENIED by the user. Choose a different approach or ask the user."
                            )
                            continue
                        if always_confirm:
                            self._audit_event(
                                "destructive_confirmed",
                                f"User explicitly approved high-risk tool '{call.tool}'.",
                                severity="warn",
                                target=str(call.arguments.get("path") or call.arguments.get("command") or call.tool)[:200],
                            )
                    else:
                        log = AgentToolLog(
                            call_id=call_id,
                            iteration=iteration,
                            tool=call.tool,
                            arguments=call.arguments,
                            status="running",
                        )
                        run.tool_logs.append(log)

                    # Create an automatic checkpoint once before the first file mutation in this run.
                    if (
                        call.tool in {"write_file", "create_file", "edit_file", "delete_file"}
                        and not checkpoint_taken
                        and self._git is not None
                        and ws_root is not None
                    ):
                        checkpoint_taken = True
                        try:
                            cp = self._git.create_checkpoint(ws_root, label=f"agent-{run.run_id}")
                            yield {"type": "checkpoint_created", "run_id": run.run_id, "checkpoint": cp}
                        except Exception:
                            pass

                    log.status = "running"
                    yield {
                        "type": "tool_start",
                        "run_id": run.run_id,
                        "iteration": iteration,
                        "call_id": call_id,
                        "tool": call.tool,
                        "arguments": call.arguments,
                    }

                    tool_task = asyncio.create_task(self._executor.execute(call.tool, call.arguments))
                    run.active_tool_task = tool_task
                    try:
                        result: ToolResult = await tool_task
                    except asyncio.CancelledError:
                        log.status = "denied"
                        log.error = "Tool execution cancelled by user."
                        run.status = "cancelled"
                        yield {"type": "tool_result", "run_id": run.run_id, "log": log.to_dict()}
                        yield self._finish_event(run, "Run cancelled while executing tool.")
                        return
                    finally:
                        run.active_tool_task = None

                    log.status = "ok" if result.ok else "error"
                    log.output = result.output
                    log.error = result.error
                    log.duration_ms = result.duration_ms
                    run.updated_at = _now_iso()

                    self._record_telemetry(run, call.tool, call.arguments, result)
                    if run.plan and call.tool in {"write_file", "create_file", "edit_file", "run_tests"}:
                        self._advance_plan_step(run)

                    yield {
                        "type": "tool_result",
                        "run_id": run.run_id,
                        "iteration": iteration,
                        "log": log.to_dict(),
                        "mutated_fs": bool(result.data.get("mutated_fs")),
                    }
                    yield {"type": "telemetry_update", "run_id": run.run_id, "telemetry": run.telemetry_dict()}
                    observations.append(result.format_observation())

                messages.append(
                    ChatMessage(
                        role="user",
                        content="## Tool Results\n\n" + "\n\n---\n\n".join(observations),
                    )
                )

            run.status = "max_iterations"
            run.final_message = (
                f"Reached maximum iteration limit ({capped_iters}) before receiving a final summary."
            )
            yield {"type": "telemetry_update", "run_id": run.run_id, "telemetry": run.telemetry_dict()}
            yield self._finish_event(run, run.final_message)
        except Exception as exc:
            run.status = "error"
            run.error = f"{exc.__class__.__name__}: {exc}"
            run.errors_encountered.append(run.error)
            self._audit_event("agent_error", run.error, severity="high", target=run.run_id)
            yield {"type": "error", "run_id": run.run_id, "error": run.error}
            yield self._finish_event(run, "")
        finally:
            if tracks_mutation:
                remaining = self._active_mutating_runs.get(ws_key, 1) - 1
                if remaining <= 0:
                    self._active_mutating_runs.pop(ws_key, None)
                else:
                    self._active_mutating_runs[ws_key] = remaining
            self._persist_run(run)

    def _finish_event(self, run: AgentRun, message: str) -> dict[str, Any]:
        run.final_message = message
        run.updated_at = _now_iso()
        self._persist_run(run)
        return {
            "type": "run_complete",
            "run_id": run.run_id,
            "mode": run.mode,
            "status": run.status,
            "iteration": run.iteration,
            "final_message": message,
            "error": run.error,
        }
