"""REST and WebSocket API routes for the real integrated terminal."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from app.agent.risk import classify_command_risk
from app.tools.filesystem import FilesystemWorkspaceService, WorkspaceSecurityError
from app.tools.terminal import ShellType, TerminalProcessManager, detect_shells

router = APIRouter(prefix="/terminal", tags=["terminal"])


class CreateSessionRequest(BaseModel):
    shell: ShellType | None = Field(default=None)
    subdir: str = Field(default="")
    title: str | None = Field(default=None, max_length=60)
    timeout_seconds: float = Field(default=120.0, ge=5.0, le=600.0)


class UpdateSessionRequest(BaseModel):
    title: str | None = Field(default=None, max_length=60)
    timeout_seconds: float | None = Field(default=None, ge=5.0, le=600.0)


class ExecCommandRequest(BaseModel):
    command: str = Field(..., min_length=1)
    timeout_seconds: float | None = Field(default=None, ge=5.0, le=600.0)


def _tm(request: Request) -> TerminalProcessManager:
    return request.app.state.terminal_manager


def _fs(request: Request) -> FilesystemWorkspaceService:
    return request.app.state.fs_service


@router.get("/shells")
def list_available_shells() -> dict[str, Any]:
    return {"shells": [s.to_dict() for s in detect_shells()]}


@router.get("/sessions")
def list_sessions(request: Request) -> dict[str, Any]:
    return {"sessions": _tm(request).list_sessions()}


@router.post("/sessions")
def create_session(body: CreateSessionRequest, request: Request) -> dict[str, Any]:
    fs_service = _fs(request)
    workspace_root = fs_service.get_active_workspace_root()
    if workspace_root is None:
        raise HTTPException(
            status_code=400,
            detail="No active workspace directory is open. Open a project folder before starting a terminal.",
        )
    try:
        session = _tm(request).create_session(
            workspace_root=workspace_root,
            shell=body.shell,
            subdir=body.subdir,
            title=body.title,
            timeout_seconds=body.timeout_seconds,
        )
        return session.to_dict(include_history=True)
    except WorkspaceSecurityError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except (FileNotFoundError, ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/sessions/{session_id}")
def get_session(session_id: str, request: Request) -> dict[str, Any]:
    try:
        return _tm(request).get_session(session_id).to_dict(include_history=True)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.patch("/sessions/{session_id}")
def update_session(
    session_id: str,
    body: UpdateSessionRequest,
    request: Request,
) -> dict[str, Any]:
    try:
        session = _tm(request).get_session(session_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    if body.title is not None and body.title.strip():
        session.title = body.title.strip()
    if body.timeout_seconds is not None:
        session.timeout_seconds = body.timeout_seconds
    return session.to_dict()


@router.post("/sessions/{session_id}/terminate")
async def terminate_running_command(session_id: str, request: Request) -> dict[str, Any]:
    try:
        killed = await _tm(request).terminate_session(session_id)
        return {"session_id": session_id, "terminated": killed}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.delete("/sessions/{session_id}")
async def close_session(session_id: str, request: Request) -> dict[str, Any]:
    await _tm(request).close_session(session_id)
    return {"closed": session_id}


@router.websocket("/ws/{session_id}")
async def terminal_websocket(websocket: WebSocket, session_id: str) -> None:
    # CSWSH protection: only permit allowed local origins when Origin header is present.
    origin = websocket.headers.get("origin")
    if origin:
        allowed_origins = set(getattr(websocket.app.state.settings, "cors_origins", []))
        if origin not in allowed_origins:
            audit = getattr(websocket.app.state, "audit_logger", None)
            if audit is not None:
                audit.record(
                    "ws_origin_blocked",
                    severity="high",
                    message=f"Blocked terminal WebSocket connection from disallowed origin: {origin}",
                    actor="websocket",
                    target=session_id,
                )
            await websocket.close(code=4403, reason="Disallowed origin.")
            return

    manager: TerminalProcessManager = websocket.app.state.terminal_manager
    try:
        session = manager.get_session(session_id)
    except KeyError:
        await websocket.close(code=4404, reason="Terminal session not found.")
        return

    await websocket.accept()
    queue = session.subscribe()

    # Send current session state and scrollback replay immediately on connect.
    await websocket.send_json(
        {
            "type": "session",
            "session": session.to_dict(),
        }
    )
    if session.history:
        await websocket.send_json(
            {
                "type": "history",
                "events": list(session.history),
            }
        )

    async def writer_loop() -> None:
        while True:
            event = await queue.get()
            await websocket.send_json(event)

    writer_task = asyncio.create_task(writer_loop())
    running_tasks: set[asyncio.Task[Any]] = set()

    try:
        while True:
            payload = await websocket.receive_json()
            msg_type = payload.get("type")

            if msg_type == "exec":
                command = str(payload.get("command") or "")
                if len(command) > 8_000:
                    await websocket.send_json({"type": "error", "message": "Command exceeds maximum length (8000 chars)."})
                    continue
                policy = getattr(websocket.app.state, "security_policy", None)
                audit = getattr(websocket.app.state, "audit_logger", None)
                if policy is not None and not policy.get_policy().get("allow_shell_execution", True):
                    if audit is not None:
                        audit.record("command_blocked", severity="warn", message="Shell execution blocked by security policy.", actor="terminal", target=command[:200])
                    await websocket.send_json({"type": "error", "message": "Shell execution is disabled by the active security policy."})
                    continue
                risk, _, reason = classify_command_risk(command)
                if risk == "high" and audit is not None:
                    audit.record(
                        "command_high_risk",
                        severity="warn",
                        message=f"High-risk command run in interactive terminal: {reason}",
                        actor="terminal_user",
                        target=command[:200],
                    )
                timeout_override = payload.get("timeout_seconds")
                timeout_val = (
                    float(timeout_override)
                    if isinstance(timeout_override, (int, float))
                    else None
                )
                task = asyncio.create_task(session.execute(command, timeout_seconds=timeout_val))
                running_tasks.add(task)
                task.add_done_callback(running_tasks.discard)
            elif msg_type == "stdin":
                data = str(payload.get("data") or "")
                await session.send_stdin(data)
            elif msg_type == "terminate":
                await session.terminate()
            elif msg_type == "ping":
                await websocket.send_json({"type": "pong"})
    except WebSocketDisconnect:
        pass
    finally:
        session.unsubscribe(queue)
        writer_task.cancel()
        try:
            await writer_task
        except asyncio.CancelledError:
            pass
