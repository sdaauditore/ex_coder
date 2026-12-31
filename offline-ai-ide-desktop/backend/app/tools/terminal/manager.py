"""Workspace-scoped terminal process manager with real-time streaming and isolation."""

from __future__ import annotations

import asyncio
import os
import signal
import subprocess
import tempfile
import uuid
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from app.tools.filesystem.security import WorkspaceSecurityError, resolve_workspace_path
from app.tools.terminal.shells import ShellType, get_default_shell, get_shell_executable

SessionStatus = Literal["idle", "running", "timed_out", "terminated", "error"]

MAX_SESSIONS = 10
MAX_HISTORY_EVENTS = 600
MAX_COMMAND_CHARS = 8_000
DEFAULT_TIMEOUT_SECONDS = 120.0
MIN_TIMEOUT_SECONDS = 5.0
MAX_TIMEOUT_SECONDS = 600.0

# Strip unrelated sensitive tokens from child shell environments if present.
_REDACTED_ENV_PREFIXES = (
    "OPENAI_",
    "ANTHROPIC_",
    "GOOGLE_API_",
    "GOOGLE_APPLICATION_CREDENTIALS",
    "FIREBASE_TOKEN",
    "AWS_SECRET_",
    "AWS_SESSION_",
    "GITHUB_TOKEN",
    "GH_TOKEN",
    "HF_TOKEN",
    "AZURE_CLIENT_SECRET",
    "DATABASE_URL",
    "SECRET_KEY",
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _build_isolated_env() -> dict[str, str]:
    env: dict[str, str] = {}
    for key, value in os.environ.items():
        if key.upper().startswith(_REDACTED_ENV_PREFIXES):
            continue
        env[key] = value
    env["PYTHONUNBUFFERED"] = "1"
    env.setdefault("TERM", "xterm-256color")
    env["OFFLINE_AI_IDE_TERMINAL"] = "1"
    return env


def _is_within_root(candidate: Path, root: Path) -> bool:
    try:
        candidate.resolve(strict=False).relative_to(root.resolve(strict=False))
        return True
    except ValueError:
        return False


def _kill_process_tree(pid: int) -> None:
    """Terminate a running process and all of its spawned child processes."""
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
                check=False,
            )
        except Exception:
            pass
    else:
        try:
            os.killpg(os.getpgid(pid), signal.SIGKILL)
        except ProcessLookupError:
            pass
        except Exception:
            try:
                os.kill(pid, signal.SIGKILL)
            except Exception:
                pass


def _build_shell_argv(
    shell: ShellType,
    executable: str,
    command: str,
    cwd_file: Path,
) -> list[str]:
    cwd_str = str(cwd_file)
    if shell == "powershell":
        # Reset LASTEXITCODE so cmdlets aren't polluted by a prior native exit code,
        # capture final working directory safely, and propagate the real exit status.
        ps_cwd = cwd_str.replace("'", "''")
        wrapped = (
            "$ErrorActionPreference = 'Continue'; "
            "$global:LASTEXITCODE = 0; "
            f"& {{ {command} }}; "
            "$__ide_ok = $?; "
            "$__ide_rc = $global:LASTEXITCODE; "
            f"try {{ (Get-Location).Path | Set-Content -LiteralPath '{ps_cwd}' -NoNewline -Encoding UTF8 }} catch {{}}; "
            "if ($__ide_rc -ne 0) { exit $__ide_rc } elseif (-not $__ide_ok) { exit 1 } else { exit 0 }"
        )
        return [executable, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", wrapped]

    if shell == "cmd":
        # Wrap command cleanly so we capture the post-command working directory and exit code.
        # Note: `set "__ide_rc=%ERRORLEVEL%"` inside a parenthesized block needs delayed expansion or call.
        bat_wrapper = (
            "@echo off\r\n"
            "chcp 65001 >nul 2>nul\r\n"
            f"{command}\r\n"
            "set __ide_rc=%ERRORLEVEL%\r\n"
            f"cd > \"{cwd_str}\" 2>nul\r\n"
            "exit /b %__ide_rc%\r\n"
        )
        cmd_script = cwd_file.with_suffix(".cmd")
        cmd_script.write_text(bat_wrapper, encoding="utf-8")
        return [executable, "/d", "/c", str(cmd_script)]

    # bash (Linux bash or Windows Git Bash)
    bash_cwd = cwd_str.replace("\\", "/")
    if os.name == "nt" and len(bash_cwd) >= 2 and bash_cwd[1] == ":":
        # Convert D:/path -> /d/path for MSYS/Git Bash compatibility
        bash_cwd = f"/{bash_cwd[0].lower()}{bash_cwd[2:]}"
    escaped_cwd = bash_cwd.replace("'", "'\\''")
    wrapped = (
        f"{command}\n"
        "__ide_rc=$?\n"
        f"(pwd -W 2>/dev/null || pwd) > '{escaped_cwd}' 2>/dev/null || true\n"
        "exit $__ide_rc\n"
    )
    return [executable, "-c", wrapped]


@dataclass
class TerminalSession:
    session_id: str
    title: str
    shell: ShellType
    executable: str
    workspace_root: Path
    cwd: Path
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
    status: SessionStatus = "idle"
    last_exit_code: int | None = None
    last_command: str | None = None
    created_at: str = field(default_factory=_now_iso)
    updated_at: str = field(default_factory=_now_iso)
    history: deque[dict[str, Any]] = field(default_factory=lambda: deque(maxlen=MAX_HISTORY_EVENTS))
    _process: asyncio.subprocess.Process | None = field(default=None, repr=False)
    _subscribers: set[asyncio.Queue[dict[str, Any]]] = field(default_factory=set, repr=False)
    _terminate_requested: bool = field(default=False, repr=False)
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)
    _env: dict[str, str] = field(default_factory=_build_isolated_env, repr=False)

    def to_dict(self, *, include_history: bool = False) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "session_id": self.session_id,
            "title": self.title,
            "shell": self.shell,
            "executable": self.executable,
            "workspace_root": str(self.workspace_root),
            "cwd": str(self.cwd),
            "timeout_seconds": self.timeout_seconds,
            "status": self.status,
            "last_exit_code": self.last_exit_code,
            "last_command": self.last_command,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "history_count": len(self.history),
        }
        if include_history:
            payload["history"] = list(self.history)
        return payload

    def _record_and_broadcast(self, event: dict[str, Any], *, persist: bool = True) -> None:
        self.updated_at = _now_iso()
        if persist:
            self.history.append(event)
        stale: list[asyncio.Queue[dict[str, Any]]] = []
        for queue in list(self._subscribers):
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                stale.append(queue)
        for q in stale:
            self._subscribers.discard(q)

    def subscribe(self) -> asyncio.Queue[dict[str, Any]]:
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=512)
        self._subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[dict[str, Any]]) -> None:
        self._subscribers.discard(queue)

    async def send_stdin(self, data: str) -> bool:
        proc = self._process
        if proc is None or proc.stdin is None or proc.returncode is not None:
            return False
        try:
            proc.stdin.write(data.encode("utf-8", errors="replace"))
            await proc.stdin.drain()
            return True
        except Exception:
            return False

    async def terminate(self) -> bool:
        proc = self._process
        if proc is None or proc.returncode is not None:
            return False
        self._terminate_requested = True
        _kill_process_tree(proc.pid)
        return True

    async def execute(self, command: str, timeout_seconds: float | None = None) -> dict[str, Any]:
        cmd = command.strip()
        if not cmd:
            return {"status": self.status, "exit_code": self.last_exit_code}
        if len(cmd) > MAX_COMMAND_CHARS:
            msg = f"Command exceeds maximum length ({MAX_COMMAND_CHARS} chars)."
            self._record_and_broadcast(
                {
                    "type": "error",
                    "session_id": self.session_id,
                    "message": msg,
                    "timestamp": _now_iso(),
                }
            )
            return {"status": "error", "exit_code": -1, "error": msg}

        if self._lock.locked():
            self._record_and_broadcast(
                {
                    "type": "error",
                    "session_id": self.session_id,
                    "message": "A command is already running in this terminal session.",
                    "timestamp": _now_iso(),
                }
            )
            return {"status": "running", "error": "busy"}

        effective_timeout = max(
            MIN_TIMEOUT_SECONDS,
            min(MAX_TIMEOUT_SECONDS, float(timeout_seconds or self.timeout_seconds)),
        )

        async with self._lock:
            self._terminate_requested = False
            self.last_command = cmd
            self.status = "running"
            self.last_exit_code = None

            self._record_and_broadcast(
                {
                    "type": "command_start",
                    "session_id": self.session_id,
                    "command": cmd,
                    "cwd": str(self.cwd),
                    "shell": self.shell,
                    "timeout_seconds": effective_timeout,
                    "timestamp": _now_iso(),
                }
            )

            tmp_dir = Path(tempfile.mkdtemp(prefix="ide-term-"))
            cwd_file = tmp_dir / "cwd.txt"
            exit_code: int | None = None
            timed_out = False

            try:
                argv = _build_shell_argv(self.shell, self.executable, cmd, cwd_file)
                popen_kwargs: dict[str, Any] = {
                    "cwd": str(self.cwd),
                    "env": self._env,
                    "stdin": asyncio.subprocess.PIPE,
                    "stdout": asyncio.subprocess.PIPE,
                    "stderr": asyncio.subprocess.PIPE,
                }
                if os.name == "nt":
                    popen_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
                else:
                    popen_kwargs["start_new_session"] = True

                proc = await asyncio.create_subprocess_exec(*argv, **popen_kwargs)
                self._process = proc

                async def pump(stream: asyncio.StreamReader | None, stream_name: str) -> None:
                    if stream is None:
                        return
                    while True:
                        chunk = await stream.read(1024)
                        if not chunk:
                            break
                        text = chunk.decode("utf-8", errors="replace")
                        self._record_and_broadcast(
                            {
                                "type": stream_name,
                                "session_id": self.session_id,
                                "data": text,
                                "timestamp": _now_iso(),
                            }
                        )

                stdout_task = asyncio.create_task(pump(proc.stdout, "stdout"))
                stderr_task = asyncio.create_task(pump(proc.stderr, "stderr"))

                try:
                    await asyncio.wait_for(
                        asyncio.gather(stdout_task, stderr_task, proc.wait()),
                        timeout=effective_timeout,
                    )
                    exit_code = proc.returncode
                except asyncio.TimeoutError:
                    timed_out = True
                    _kill_process_tree(proc.pid)
                    await asyncio.gather(stdout_task, stderr_task, proc.wait(), return_exceptions=True)
                    exit_code = -1

                # Check post-command working directory and enforce workspace containment.
                if cwd_file.is_file() and not timed_out and not self._terminate_requested:
                    raw_cwd = cwd_file.read_text(encoding="utf-8-sig", errors="replace").strip()
                    if raw_cwd:
                        # Handle Git Bash MSYS paths like /c/folder on Windows.
                        if os.name == "nt" and len(raw_cwd) >= 2 and raw_cwd[0] == "/" and raw_cwd[1].isalpha() and raw_cwd[2:3] in {"/", ""}:
                            raw_cwd = f"{raw_cwd[1].upper()}:{raw_cwd[2:]}"
                        try:
                            new_cwd = Path(raw_cwd).resolve()
                            if new_cwd.is_dir() and _is_within_root(new_cwd, self.workspace_root):
                                if new_cwd != self.cwd:
                                    self.cwd = new_cwd
                                    self._record_and_broadcast(
                                        {
                                            "type": "cwd",
                                            "session_id": self.session_id,
                                            "cwd": str(self.cwd),
                                            "timestamp": _now_iso(),
                                        }
                                    )
                            elif not _is_within_root(new_cwd, self.workspace_root):
                                self._record_and_broadcast(
                                    {
                                        "type": "stderr",
                                        "session_id": self.session_id,
                                        "data": f"\n[workspace guard] Working directory change outside workspace root blocked ({new_cwd}). Staying in {self.cwd}.\n",
                                        "timestamp": _now_iso(),
                                    }
                                )
                        except OSError:
                            pass

                if timed_out:
                    self.status = "timed_out"
                    self._record_and_broadcast(
                        {
                            "type": "stderr",
                            "session_id": self.session_id,
                            "data": f"\n[timeout] Command exceeded {effective_timeout:g}s and was terminated.\n",
                            "timestamp": _now_iso(),
                        }
                    )
                elif self._terminate_requested:
                    self.status = "terminated"
                    self._record_and_broadcast(
                        {
                            "type": "stderr",
                            "session_id": self.session_id,
                            "data": "\n[terminated] Process killed by user.\n",
                            "timestamp": _now_iso(),
                        }
                    )
                else:
                    self.status = "idle"

                self.last_exit_code = exit_code
                self._record_and_broadcast(
                    {
                        "type": "command_end",
                        "session_id": self.session_id,
                        "status": self.status,
                        "exit_code": exit_code,
                        "cwd": str(self.cwd),
                        "timestamp": _now_iso(),
                    }
                )
                return {
                    "status": self.status,
                    "exit_code": exit_code,
                    "cwd": str(self.cwd),
                }
            except Exception as exc:
                self.status = "error"
                self.last_exit_code = -1
                self._record_and_broadcast(
                    {
                        "type": "error",
                        "session_id": self.session_id,
                        "message": f"Failed to execute command: {exc}",
                        "timestamp": _now_iso(),
                    }
                )
                self._record_and_broadcast(
                    {
                        "type": "command_end",
                        "session_id": self.session_id,
                        "status": "error",
                        "exit_code": -1,
                        "cwd": str(self.cwd),
                        "timestamp": _now_iso(),
                    }
                )
                return {"status": "error", "exit_code": -1, "error": str(exc)}
            finally:
                self._process = None
                try:
                    for item in tmp_dir.iterdir():
                        item.unlink(missing_ok=True)
                    tmp_dir.rmdir()
                except OSError:
                    pass


class TerminalProcessManager:
    """Manages active interactive terminal sessions scoped to workspaces."""

    def __init__(self) -> None:
        self._sessions: dict[str, TerminalSession] = {}
        self._counter = 0

    def list_sessions(self) -> list[dict[str, Any]]:
        return [s.to_dict() for s in self._sessions.values()]

    def get_session(self, session_id: str) -> TerminalSession:
        session = self._sessions.get(session_id)
        if session is None:
            raise KeyError(f"Terminal session not found: {session_id}")
        return session

    def create_session(
        self,
        workspace_root: Path,
        *,
        shell: ShellType | None = None,
        subdir: str = "",
        title: str | None = None,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> TerminalSession:
        if len(self._sessions) >= MAX_SESSIONS:
            raise RuntimeError(f"Maximum concurrent terminal sessions reached ({MAX_SESSIONS}).")

        resolved_root = workspace_root.resolve()
        if not resolved_root.is_dir():
            raise FileNotFoundError(f"Workspace directory does not exist: {resolved_root}")

        cwd, _ = resolve_workspace_path(resolved_root, subdir, allow_root=True)
        if not cwd.is_dir():
            raise WorkspaceSecurityError(f"Initial directory is not a folder: {cwd}")

        target_shell = shell or get_default_shell()
        shell_info = get_shell_executable(target_shell)

        self._counter += 1
        session_id = f"term-{uuid.uuid4().hex[:8]}"
        session_title = title.strip() if title and title.strip() else f"{shell_info.label} #{self._counter}"

        session = TerminalSession(
            session_id=session_id,
            title=session_title,
            shell=shell_info.id,
            executable=shell_info.executable or target_shell,
            workspace_root=resolved_root,
            cwd=cwd,
            timeout_seconds=max(MIN_TIMEOUT_SECONDS, min(MAX_TIMEOUT_SECONDS, float(timeout_seconds))),
        )
        self._sessions[session_id] = session
        return session

    async def terminate_session(self, session_id: str) -> bool:
        session = self.get_session(session_id)
        return await session.terminate()

    async def close_session(self, session_id: str) -> None:
        session = self._sessions.pop(session_id, None)
        if session is not None:
            await session.terminate()

    async def shutdown_all(self) -> None:
        for sid in list(self._sessions.keys()):
            await self.close_session(sid)
