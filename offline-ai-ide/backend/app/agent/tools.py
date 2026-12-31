"""Real workspace-scoped tools exposed to the autonomous AI coding agent.

Every tool executes against the real active workspace using the backend
filesystem, terminal, git, and Python subsystems. Nothing is simulated.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import tempfile
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal

from app.tools.filesystem import (
    BinaryFileError,
    FileConflictError,
    FilesystemWorkspaceService,
    WorkspaceSecurityError,
    resolve_workspace_path,
)
from app.tools.terminal import TerminalProcessManager

RiskLevel = Literal["low", "medium", "high"]

MAX_TOOL_OUTPUT_CHARS = 8_000


def _clip(text: str, limit: int = MAX_TOOL_OUTPUT_CHARS) -> str:
    if len(text) <= limit:
        return text
    return f"{text[:limit]}\n... [output truncated, {len(text) - limit} more chars]"


@dataclass(frozen=True)
class ToolDefinition:
    name: str
    description: str
    risk: RiskLevel
    requires_approval: bool
    always_confirm: bool
    parameters: dict[str, Any]
    required: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "risk": self.risk,
            "requires_approval": self.requires_approval,
            "always_confirm": self.always_confirm,
            "parameters": self.parameters,
            "required": list(self.required),
        }


@dataclass
class ToolResult:
    tool: str
    ok: bool
    output: str
    error: str | None = None
    duration_ms: int = 0
    data: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def format_observation(self) -> str:
        header = f"Tool `{self.tool}` executed ({self.duration_ms}ms) — OK: {self.ok}"
        parts = [header]
        if self.output:
            parts.append(f"Output:\n{self.output}")
        if self.error:
            parts.append(f"Error:\n{self.error}")
        return "\n".join(parts)


TOOL_DEFINITIONS: dict[str, ToolDefinition] = {
    "list_directory": ToolDefinition(
        name="list_directory",
        description="List files and folders inside the active workspace (ignores node_modules, .git, dist, build, __pycache__, venv).",
        risk="low",
        requires_approval=False,
        always_confirm=False,
        parameters={"path": {"type": "string", "description": "Optional workspace-relative subfolder (default root)."}},
    ),
    "read_file": ToolDefinition(
        name="read_file",
        description="Read text contents of a workspace file, optionally sliced by 1-indexed line range.",
        risk="low",
        requires_approval=False,
        always_confirm=False,
        parameters={
            "path": {"type": "string", "description": "Workspace-relative file path."},
            "start_line": {"type": "integer", "description": "Optional 1-indexed starting line."},
            "end_line": {"type": "integer", "description": "Optional 1-indexed inclusive ending line."},
        },
        required=("path",),
    ),
    "write_file": ToolDefinition(
        name="write_file",
        description="Overwrite (or create) a workspace file atomically with full content.",
        risk="medium",
        requires_approval=True,
        always_confirm=False,
        parameters={
            "path": {"type": "string", "description": "Workspace-relative file path."},
            "content": {"type": "string", "description": "Full text content to write."},
            "encoding": {"type": "string", "description": "Optional encoding (default utf-8)."},
        },
        required=("path", "content"),
    ),
    "create_file": ToolDefinition(
        name="create_file",
        description="Create a new file in the workspace (fails if file already exists).",
        risk="medium",
        requires_approval=True,
        always_confirm=False,
        parameters={
            "path": {"type": "string", "description": "Workspace-relative file path."},
            "content": {"type": "string", "description": "Initial file content."},
            "encoding": {"type": "string", "description": "Optional encoding (default utf-8)."},
        },
        required=("path",),
    ),
    "edit_file": ToolDefinition(
        name="edit_file",
        description="Replace an exact unique target substring inside an existing workspace file.",
        risk="medium",
        requires_approval=True,
        always_confirm=False,
        parameters={
            "path": {"type": "string", "description": "Workspace-relative file path."},
            "target": {"type": "string", "description": "Exact existing text to replace (must occur once)."},
            "replacement": {"type": "string", "description": "Replacement text."},
        },
        required=("path", "target", "replacement"),
    ),
    "delete_file": ToolDefinition(
        name="delete_file",
        description="Delete a file or folder inside the workspace. Always requires explicit user approval.",
        risk="high",
        requires_approval=True,
        always_confirm=True,
        parameters={
            "path": {"type": "string", "description": "Workspace-relative file or folder path."},
        },
        required=("path",),
    ),
    "search_files": ToolDefinition(
        name="search_files",
        description="Search workspace filenames by substring (ignores build/cache/venv folders).",
        risk="low",
        requires_approval=False,
        always_confirm=False,
        parameters={
            "query": {"type": "string", "description": "Case-insensitive filename/path substring."},
            "limit": {"type": "integer", "description": "Max results (default 50)."},
        },
        required=("query",),
    ),
    "search_code": ToolDefinition(
        name="search_code",
        description="Search inside workspace source code files (plain text or regex).",
        risk="low",
        requires_approval=False,
        always_confirm=False,
        parameters={
            "query": {"type": "string", "description": "Text or regex pattern to find."},
            "case_sensitive": {"type": "boolean"},
            "whole_word": {"type": "boolean"},
            "regex": {"type": "boolean"},
        },
        required=("query",),
    ),
    "execute_terminal": ToolDefinition(
        name="execute_terminal",
        description="Execute a shell command inside the workspace root with timeout and real stdout/stderr capture.",
        risk="medium",
        requires_approval=True,
        always_confirm=False,
        parameters={
            "command": {"type": "string", "description": "Command line to run."},
            "timeout_seconds": {"type": "number", "description": "Optional timeout (5-300s, default 60s)."},
            "shell": {"type": "string", "description": "Optional shell: powershell, cmd, or bash."},
        },
        required=("command",),
    ),
    "execute_python": ToolDefinition(
        name="execute_python",
        description="Execute Python code or a workspace Python script using the active Python interpreter.",
        risk="medium",
        requires_approval=True,
        always_confirm=False,
        parameters={
            "code": {"type": "string", "description": "Inline Python source code to execute."},
            "script_path": {"type": "string", "description": "Workspace-relative path to a .py script to execute."},
            "args": {"type": "array", "description": "Optional CLI argument strings passed to the script."},
            "timeout_seconds": {"type": "number", "description": "Optional timeout (5-300s, default 60s)."},
        },
    ),
    "inspect_git": ToolDefinition(
        name="inspect_git",
        description="Run read-only git inspection (status, diff, log, branch) in the active workspace.",
        risk="low",
        requires_approval=False,
        always_confirm=False,
        parameters={
            "action": {"type": "string", "description": "One of: status, diff, log, branch."},
            "path": {"type": "string", "description": "Optional relative path filter for diff/log."},
        },
    ),
    "run_tests": ToolDefinition(
        name="run_tests",
        description=(
            "Detect and run the project's real test suite or checks "
            "(auto, pytest, unittest, npm, typescript, php, phpunit, sql) "
            "inside the workspace root. Returns structured failures, located source files, "
            "exact exit code, and raw output."
        ),
        risk="medium",
        requires_approval=True,
        always_confirm=False,
        parameters={
            "framework": {
                "type": "string",
                "description": "auto, pytest, unittest, npm, typescript, php, phpunit, or sql.",
            },
            "target": {"type": "string", "description": "Optional relative test file/directory."},
            "cwd": {"type": "string", "description": "Optional relative subfolder (e.g. backend, frontend)."},
            "timeout_seconds": {"type": "number", "description": "Optional timeout (5-300s, default 120s)."},
            "previous_run_id": {"type": "string", "description": "Optional prior failed run_id to verify resolution."},
        },
    ),
}


def get_tool_catalog() -> list[dict[str, Any]]:
    return [defn.to_dict() for defn in TOOL_DEFINITIONS.values()]


class AgentToolExecutor:
    """Executes validated agent tool calls strictly inside the active workspace."""

    def __init__(
        self,
        fs_service: FilesystemWorkspaceService,
        terminal_manager: TerminalProcessManager,
        testing_service: Any | None = None,
    ) -> None:
        self._fs = fs_service
        self._terminal = terminal_manager
        self._testing = testing_service

    def _require_root(self) -> Path:
        root = self._fs.get_active_workspace_root()
        if root is None:
            raise FileNotFoundError("No active workspace directory is open.")
        return root

    async def execute(self, tool_name: str, args: dict[str, Any]) -> ToolResult:
        started = time.perf_counter()

        def finish(ok: bool, output: str = "", error: str | None = None, data: dict[str, Any] | None = None) -> ToolResult:
            elapsed = int((time.perf_counter() - started) * 1000)
            return ToolResult(
                tool=tool_name,
                ok=ok,
                output=_clip(output),
                error=_clip(error) if error else None,
                duration_ms=elapsed,
                data=data or {},
            )

        try:
            if tool_name == "list_directory":
                rel = str(args.get("path") or "")
                tree_data = self._fs.get_tree(relative_path=rel)
                lines: list[str] = []

                def walk(nodes: list[dict[str, Any]], depth: int = 0) -> None:
                    if depth > 4 or len(lines) >= 200:
                        return
                    indent = "  " * depth
                    for n in nodes:
                        if len(lines) >= 200:
                            lines.append(f"{indent}... (truncated)")
                            return
                        suffix = "/" if n["type"] == "folder" else ""
                        lines.append(f"{indent}{n['name']}{suffix}")
                        if n["type"] == "folder" and n.get("children"):
                            walk(n["children"], depth + 1)

                walk(tree_data.get("tree") or [])
                return finish(True, "\n".join(lines) or "(empty directory)", data={"entry_count": tree_data["entry_count"]})

            if tool_name == "read_file":
                rel = str(args["path"])
                info = self._fs.read_file(rel)
                content = info["content"]
                start_line = args.get("start_line")
                end_line = args.get("end_line")
                if start_line is not None or end_line is not None:
                    lines = content.splitlines()
                    s = max(1, int(start_line or 1))
                    e = min(len(lines), int(end_line or len(lines)))
                    content = "\n".join(f"{idx}: {lines[idx - 1]}" for idx in range(s, e + 1))
                return finish(True, content, data={"path": info["path"], "encoding": info["encoding"]})

            if tool_name == "write_file":
                rel = str(args["path"])
                content = str(args["content"])
                encoding = str(args.get("encoding") or "utf-8")
                res = self._fs.write_file(rel, content, encoding=encoding, force=True)
                return finish(
                    True,
                    f"Wrote {res['size_bytes']} bytes to {res['path']} ({res['encoding']}).",
                    data={"path": res["path"], "mutated_fs": True},
                )

            if tool_name == "create_file":
                rel = str(args["path"])
                content = str(args.get("content") or "")
                encoding = str(args.get("encoding") or "utf-8")
                res = self._fs.create_file(rel, content, encoding=encoding)
                return finish(
                    True,
                    f"Created {res['path']} ({res['size_bytes']} bytes).",
                    data={"path": res["path"], "mutated_fs": True},
                )

            if tool_name == "edit_file":
                rel = str(args["path"])
                target = str(args["target"])
                replacement = str(args["replacement"])
                if not target:
                    return finish(False, error="Parameter 'target' cannot be empty.")
                info = self._fs.read_file(rel)
                content = info["content"]
                count = content.count(target)
                if count == 0:
                    return finish(False, error=f"Target snippet not found in '{rel}'. Read the file first and copy the exact text.")
                if count > 1:
                    return finish(False, error=f"Target snippet matched {count} locations in '{rel}'. Include more surrounding lines to make it unique.")
                updated = content.replace(target, replacement, 1)
                res = self._fs.write_file(rel, updated, encoding=info["encoding"], force=True)
                return finish(
                    True,
                    f"Updated {res['path']} ({res['size_bytes']} bytes).",
                    data={"path": res["path"], "mutated_fs": True},
                )

            if tool_name == "delete_file":
                rel = str(args["path"])
                res = self._fs.delete_entry(rel, confirm=True)
                return finish(
                    True,
                    f"Deleted {res['type']} '{res['deleted']}'.",
                    data={"path": res["deleted"], "mutated_fs": True},
                )

            if tool_name == "search_files":
                q = str(args["query"])
                limit = max(1, min(100, int(args.get("limit") or 50)))
                res = self._fs.search_files(q, limit=limit)
                lines = [item["path"] for item in res["results"]]
                return finish(True, "\n".join(lines) or "(no matching files)", data={"count": res["count"]})

            if tool_name == "search_code":
                res = self._fs.search_content(
                    str(args["query"]),
                    case_sensitive=bool(args.get("case_sensitive", False)),
                    whole_word=bool(args.get("whole_word", False)),
                    regex=bool(args.get("regex", False)),
                    max_results=80,
                )
                lines: list[str] = []
                for grp in res["groups"]:
                    for m in grp["matches"]:
                        lines.append(f"{grp['path']}:{m['line']}:{m['column']}: {m['text']}")
                return finish(True, "\n".join(lines) or "(no matches)", data={"total_matches": res["total_matches"]})

            if tool_name == "execute_terminal":
                root = self._require_root()
                command = str(args["command"])
                timeout = max(5.0, min(300.0, float(args.get("timeout_seconds") or 60.0)))
                shell = args.get("shell")
                shell_val = shell if shell in {"powershell", "cmd", "bash"} else None
                sess = self._terminal.create_session(
                    workspace_root=root,
                    shell=shell_val,
                    title="Agent Command",
                    timeout_seconds=timeout,
                )
                try:
                    result = await sess.execute(command, timeout_seconds=timeout)
                    stdout = "".join(e["data"] for e in sess.history if e["type"] == "stdout")
                    stderr = "".join(e["data"] for e in sess.history if e["type"] == "stderr")
                    exit_code = result.get("exit_code")
                    ok = exit_code == 0 and result.get("status") == "idle"
                    out_parts = []
                    if stdout.strip():
                        out_parts.append(stdout.rstrip())
                    if stderr.strip():
                        out_parts.append(f"[stderr]\n{stderr.rstrip()}")
                    out_parts.append(f"[exit_code={exit_code}, status={result.get('status')}]")
                    return finish(
                        ok,
                        output="\n".join(out_parts),
                        error=None if ok else (stderr.strip() or f"Command exited with code {exit_code} ({result.get('status')})."),
                        data={"exit_code": exit_code, "status": result.get("status")},
                    )
                finally:
                    await self._terminal.close_session(sess.session_id)

            if tool_name == "execute_python":
                return await self._run_python(args, finish)

            if tool_name == "inspect_git":
                return await self._inspect_git(args, finish)

            if tool_name == "run_tests":
                return await self._run_tests(args, finish)

            return finish(False, error=f"Unknown tool: '{tool_name}'.")
        except (WorkspaceSecurityError, FileConflictError, BinaryFileError, FileNotFoundError, ValueError) as exc:
            return finish(False, error=str(exc))
        except Exception as exc:
            return finish(False, error=f"{exc.__class__.__name__}: {exc}")

    async def _run_python(self, args: dict[str, Any], finish) -> ToolResult:
        root = self._require_root()
        code = args.get("code")
        script_path = args.get("script_path")
        cli_args = [str(a) for a in (args.get("args") or [])]
        timeout = max(5.0, min(300.0, float(args.get("timeout_seconds") or 60.0)))

        if not code and not script_path:
            return finish(False, error="Provide either 'code' or 'script_path' to execute_python.")

        tmp_script: Path | None = None
        if script_path:
            target, _ = resolve_workspace_path(root, str(script_path))
            if not target.is_file():
                return finish(False, error=f"Python script not found: {script_path}")
            argv = [sys.executable, str(target), *cli_args]
        else:
            fd, tmp_name = tempfile.mkstemp(prefix="agent-py-", suffix=".py", dir=str(root))
            tmp_script = Path(tmp_name)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(str(code))
            argv = [sys.executable, str(tmp_script), *cli_args]

        try:
            proc = await asyncio.create_subprocess_exec(
                *argv,
                cwd=str(root),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env={**os.environ, "PYTHONUNBUFFERED": "1"},
            )
            try:
                stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout)
            except asyncio.TimeoutError:
                proc.kill()
                await proc.communicate()
                return finish(False, error=f"Python execution timed out after {timeout:g}s.")

            stdout = stdout_b.decode("utf-8", errors="replace").rstrip()
            stderr = stderr_b.decode("utf-8", errors="replace").rstrip()
            ok = proc.returncode == 0
            combined = "\n".join(
                p for p in (stdout, f"[stderr]\n{stderr}" if stderr else "", f"[exit_code={proc.returncode}]") if p
            )
            return finish(
                ok,
                output=combined,
                error=None if ok else (stderr or f"Python exited with code {proc.returncode}."),
                data={"exit_code": proc.returncode},
            )
        finally:
            if tmp_script is not None and tmp_script.exists():
                tmp_script.unlink(missing_ok=True)

    async def _inspect_git(self, args: dict[str, Any], finish) -> ToolResult:
        root = self._require_root()
        action = str(args.get("action") or "status").strip().lower()
        rel_filter = args.get("path")

        allowed_cmds: dict[str, list[str]] = {
            "status": ["git", "status", "--short", "--branch"],
            "diff": ["git", "diff", "--stat"],
            "log": ["git", "log", "--oneline", "-n", "15"],
            "branch": ["git", "branch", "-a"],
        }
        if action not in allowed_cmds:
            return finish(False, error=f"Unsupported git action '{action}'. Use: status, diff, log, branch.")

        argv = list(allowed_cmds[action])
        if rel_filter and action in {"diff", "log"}:
            _, norm_rel = resolve_workspace_path(root, str(rel_filter))
            argv.extend(["--", norm_rel])

        try:
            completed = await asyncio.to_thread(
                subprocess.run,
                argv,
                cwd=str(root),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                timeout=10,
                check=False,
            )
        except FileNotFoundError:
            return finish(False, error="git is not installed or not on PATH.")
        except subprocess.TimeoutExpired:
            return finish(False, error="git command timed out.")

        stdout = completed.stdout.decode("utf-8", errors="replace").rstrip()
        stderr = completed.stderr.decode("utf-8", errors="replace").rstrip()
        ok = completed.returncode == 0
        return finish(
            ok,
            output=stdout or "(clean / empty output)",
            error=None if ok else (stderr or f"git exited with code {completed.returncode}."),
            data={"action": action, "exit_code": completed.returncode},
        )

    async def _run_tests(self, args: dict[str, Any], finish) -> ToolResult:
        root = self._require_root()
        framework = str(args.get("framework") or "auto").strip().lower()
        target = str(args.get("target") or "").strip()
        cwd = str(args.get("cwd") or "").strip()
        previous_run_id = str(args.get("previous_run_id") or "").strip() or None
        timeout = max(5.0, min(300.0, float(args.get("timeout_seconds") or 120.0)))

        if self._testing is not None:
            record = await self._testing.run_tests(
                root,
                framework=framework,
                target=target,
                cwd=cwd,
                timeout_seconds=timeout,
                previous_run_id=previous_run_id,
            )
            ok = bool(record.get("ok"))
            parts: list[str] = [
                f"Run ID: {record['run_id']} | Framework: {record['framework']} | Status: {record['status']} | Exit code: {record['exit_code']}",
                f"Summary: {record['summary']}",
            ]
            if record.get("resolved") is True:
                parts.append("Resolution: RESOLVED (previously failing run now passes).")
            elif record.get("resolved") is False:
                parts.append("Resolution: STILL FAILING.")
            if record.get("located_files"):
                parts.append("Located files: " + ", ".join(record["located_files"]))
            if record.get("failures"):
                parts.append("Parsed failures:")
                for f in record["failures"][:8]:
                    loc = f"{f.get('file')}:{f.get('line')}" if f.get("file") else "(unknown location)"
                    parts.append(f"  - [{f.get('error_type')}] {f.get('test_name')} @ {loc}: {f.get('message')}")
            if record.get("stdout"):
                parts.append(f"[stdout]\n{record['stdout'].rstrip()}")
            if record.get("stderr"):
                parts.append(f"[stderr]\n{record['stderr'].rstrip()}")
            return finish(
                ok,
                output="\n".join(parts),
                error=None if ok else (record.get("summary") or f"Tests failed ({record['status']})."),
                data={
                    "run_id": record["run_id"],
                    "framework": record["framework"],
                    "status": record["status"],
                    "exit_code": record["exit_code"],
                    "summary": record["summary"],
                    "passed_count": record["passed_count"],
                    "failed_count": record["failed_count"],
                    "located_files": record["located_files"],
                    "failures": record["failures"],
                    "resolved": record.get("resolved"),
                },
            )

        safe_target = ""
        if target:
            _, safe_target = resolve_workspace_path(root, target)

        if framework == "auto":
            if (root / "pytest.ini").is_file() or (root / "pyproject.toml").is_file() or list(root.glob("test_*.py")) or (root / "tests").is_dir():
                framework = "pytest"
            elif (root / "package.json").is_file():
                framework = "npm"
            else:
                framework = "pytest"

        if framework == "pytest":
            argv = [sys.executable, "-m", "pytest", "-v", *([safe_target] if safe_target else [])]
        elif framework == "unittest":
            argv = [sys.executable, "-m", "unittest", "discover", "-v", *([safe_target] if safe_target else [])]
        elif framework == "npm":
            npm_cmd = "npm.cmd" if os.name == "nt" else "npm"
            argv = [npm_cmd, "test"]
        else:
            return finish(False, error=f"Unsupported test framework '{framework}'. Use: auto, pytest, unittest, npm.")

        proc = await asyncio.create_subprocess_exec(
            *argv,
            cwd=str(root),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env={**os.environ, "PYTHONUNBUFFERED": "1"},
        )
        try:
            stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.communicate()
            return finish(False, error=f"Test run timed out after {timeout:g}s.")

        stdout = stdout_b.decode("utf-8", errors="replace").rstrip()
        stderr = stderr_b.decode("utf-8", errors="replace").rstrip()
        ok = proc.returncode == 0
        combined = "\n".join(
            p for p in (stdout, f"[stderr]\n{stderr}" if stderr else "", f"[exit_code={proc.returncode}]") if p
        )
        return finish(
            ok,
            output=combined,
            error=None if ok else (stderr or f"Tests failed with exit code {proc.returncode}."),
            data={"framework": framework, "exit_code": proc.returncode},
        )
