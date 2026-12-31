"""HTTP API routes for security policy, audit logs, backups, and DB integrity."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.db.database import Database
from app.security import AuditLogger, BackupManager, SecurityPolicyManager
from app.tools.filesystem import FilesystemWorkspaceService, WorkspaceSecurityError

router = APIRouter(prefix="/security", tags=["security"])


class UpdatePolicyRequest(BaseModel):
    approval_policy: str | None = Field(default=None)
    auto_backup_enabled: bool | None = Field(default=None)
    backup_retention_count: int | None = Field(default=None, ge=5, le=200)
    max_command_timeout_seconds: int | None = Field(default=None, ge=5, le=600)
    max_file_size_mb: int | None = Field(default=None, ge=1, le=20)
    allow_shell_execution: bool | None = Field(default=None)
    allow_python_execution: bool | None = Field(default=None)
    max_concurrent_agent_runs: int | None = Field(default=None, ge=1, le=2)


class RestoreBackupRequest(BaseModel):
    confirm: bool = Field(default=False)


def _policy(request: Request) -> SecurityPolicyManager:
    return request.app.state.security_policy


def _audit(request: Request) -> AuditLogger:
    return request.app.state.audit_logger


def _backups(request: Request) -> BackupManager:
    return request.app.state.backup_manager


def _fs(request: Request) -> FilesystemWorkspaceService:
    return request.app.state.fs_service


def _db(request: Request) -> Database:
    return request.app.state.database


@router.get("/policy")
def get_security_policy(request: Request) -> dict[str, Any]:
    return {"policy": _policy(request).get_policy()}


@router.put("/policy")
def update_security_policy(body: UpdatePolicyRequest, request: Request) -> dict[str, Any]:
    try:
        updated = _policy(request).update_policy(body.model_dump(exclude_none=True))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    _audit(request).record(
        "policy_updated",
        severity="info",
        message=f"Security policy updated: mode={updated['approval_policy']}, shell={updated['allow_shell_execution']}, python={updated['allow_python_execution']}, auto_backup={updated['auto_backup_enabled']}.",
        actor="user",
        metadata=updated,
    )
    return {"policy": updated}


@router.get("/audit-logs")
def list_audit_logs(
    request: Request,
    limit: int = Query(default=100, ge=1, le=300),
    severity: str = Query(default="all"),
) -> dict[str, Any]:
    return {"events": _audit(request).list_events(limit=limit, severity=severity)}


@router.post("/audit-logs/clear")
def clear_audit_logs(request: Request) -> dict[str, Any]:
    cleared = _audit(request).clear()
    _audit(request).record("audit_cleared", severity="warn", message=f"Cleared {cleared} audit log entries.", actor="user")
    return {"cleared": cleared}


@router.get("/backups")
def list_backups(request: Request, limit: int = Query(default=50, ge=1, le=200)) -> dict[str, Any]:
    root = _fs(request).get_active_workspace_root()
    if root is None:
        return {"backups": []}
    return {"backups": _backups(request).list_backups(root, limit=limit)}


@router.post("/backups/{backup_id}/restore")
def restore_backup(backup_id: str, body: RestoreBackupRequest, request: Request) -> dict[str, Any]:
    root = _fs(request).get_active_workspace_root()
    if root is None:
        raise HTTPException(status_code=400, detail="No active workspace directory is open.")
    try:
        result = _backups(request).restore_backup(root, backup_id, confirm=body.confirm)
    except WorkspaceSecurityError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    _audit(request).record(
        "backup_restored",
        severity="warn",
        message=f"Restored backup '{backup_id}' to '{result['path']}'.",
        actor="user",
        target=result["path"],
    )
    return result


@router.get("/integrity")
def check_database_integrity(request: Request) -> dict[str, Any]:
    report = _db(request).integrity_check()
    _audit(request).record(
        "db_integrity_check",
        severity="info" if report.get("ok") else "critical",
        message=f"SQLite integrity check: {report.get('status')}",
        actor="system",
        metadata={"journal_mode": report.get("journal_mode"), "size_bytes": report.get("size_bytes")},
    )
    terminal_manager = request.app.state.terminal_manager
    agent_manager = request.app.state.agent_manager
    return {
        "database": report,
        "terminal_sessions_active": len(terminal_manager.list_sessions()),
        "agent_runs_tracked": len(agent_manager.list_runs()),
        "policy": _policy(request).get_policy(),
    }
