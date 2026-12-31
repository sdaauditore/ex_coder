"""HTTP API routes for real Git operations, checkpoints, and AI code review."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.models.manager import ModelManager
from app.tools.filesystem import FilesystemWorkspaceService, WorkspaceSecurityError
from app.tools.git import GitError, GitService, run_ai_code_review

router = APIRouter(prefix="/git", tags=["git"])


class StageRequest(BaseModel):
    paths: list[str] = Field(default_factory=list)
    all: bool = Field(default=False)


class CommitRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)


class RevertRequest(BaseModel):
    path: str = Field(..., min_length=1)
    confirm: bool = Field(default=False)


class CheckpointCreateRequest(BaseModel):
    label: str = Field(default="manual", max_length=120)


class CheckpointRestoreRequest(BaseModel):
    confirm: bool = Field(default=False)


class CodeReviewRequest(BaseModel):
    path: str | None = Field(default=None)
    staged: bool = Field(default=False)
    model: str | None = Field(default=None)


def _git(request: Request) -> GitService:
    return request.app.state.git_service


def _fs(request: Request) -> FilesystemWorkspaceService:
    return request.app.state.fs_service


def _mm(request: Request) -> ModelManager:
    return request.app.state.model_manager


def _require_root(request: Request):
    root = _fs(request).get_active_workspace_root()
    if root is None:
        raise HTTPException(status_code=400, detail="No active workspace directory is open.")
    return root


def _wrap_err(exc: Exception) -> HTTPException:
    if isinstance(exc, WorkspaceSecurityError):
        return HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, KeyError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, FileNotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, (GitError, ValueError)):
        return HTTPException(status_code=400, detail=str(exc))
    return HTTPException(status_code=500, detail=str(exc))


@router.get("/status")
def git_status(request: Request) -> dict[str, Any]:
    root = _require_root(request)
    try:
        return _git(request).get_status(root)
    except Exception as exc:
        raise _wrap_err(exc) from exc


@router.get("/diff")
def git_diff(
    request: Request,
    path: str | None = Query(default=None),
    staged: bool = Query(default=False),
) -> dict[str, Any]:
    root = _require_root(request)
    try:
        return _git(request).get_diff(root, path=path, staged=staged)
    except Exception as exc:
        raise _wrap_err(exc) from exc


@router.post("/stage")
def git_stage(body: StageRequest, request: Request) -> dict[str, Any]:
    root = _require_root(request)
    try:
        return _git(request).stage_files(root, body.paths, stage_all=body.all)
    except Exception as exc:
        raise _wrap_err(exc) from exc


@router.post("/unstage")
def git_unstage(body: StageRequest, request: Request) -> dict[str, Any]:
    root = _require_root(request)
    try:
        return _git(request).unstage_files(root, body.paths, unstage_all=body.all)
    except Exception as exc:
        raise _wrap_err(exc) from exc


@router.post("/commit")
def git_commit(body: CommitRequest, request: Request) -> dict[str, Any]:
    root = _require_root(request)
    try:
        return _git(request).commit(root, body.message)
    except Exception as exc:
        raise _wrap_err(exc) from exc


@router.get("/log")
def git_log(request: Request, limit: int = Query(default=30, ge=1, le=100)) -> dict[str, Any]:
    root = _require_root(request)
    try:
        return {"commits": _git(request).get_log(root, limit=limit)}
    except Exception as exc:
        raise _wrap_err(exc) from exc


@router.post("/revert")
def git_revert(body: RevertRequest, request: Request) -> dict[str, Any]:
    root = _require_root(request)
    try:
        return _git(request).revert_file(root, body.path, confirm=body.confirm)
    except Exception as exc:
        raise _wrap_err(exc) from exc


@router.get("/checkpoints")
def list_checkpoints(request: Request) -> dict[str, Any]:
    root = _require_root(request)
    return {"checkpoints": _git(request).list_checkpoints(root)}


@router.post("/checkpoints")
def create_checkpoint(body: CheckpointCreateRequest, request: Request) -> dict[str, Any]:
    root = _require_root(request)
    try:
        return _git(request).create_checkpoint(root, label=body.label)
    except Exception as exc:
        raise _wrap_err(exc) from exc


@router.post("/checkpoints/{checkpoint_id}/restore")
def restore_checkpoint(
    checkpoint_id: str,
    body: CheckpointRestoreRequest,
    request: Request,
) -> dict[str, Any]:
    root = _require_root(request)
    try:
        return _git(request).restore_checkpoint(root, checkpoint_id, confirm=body.confirm)
    except Exception as exc:
        raise _wrap_err(exc) from exc


@router.post("/review")
async def ai_code_review(body: CodeReviewRequest, request: Request) -> dict[str, Any]:
    root = _require_root(request)
    try:
        diff_info = _git(request).get_diff(root, path=body.path, staged=body.staged)
    except Exception as exc:
        raise _wrap_err(exc) from exc

    scope = body.path or ("staged changes" if body.staged else "unstaged changes")
    return await run_ai_code_review(
        model_manager=_mm(request),
        diff_text=diff_info.get("diff") or "",
        model=body.model,
        scope_label=scope,
    )
