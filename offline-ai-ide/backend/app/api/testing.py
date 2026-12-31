"""HTTP API routes for multi-environment testing, detection, and failure analysis."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.models.manager import ModelManager
from app.tools.filesystem import FilesystemWorkspaceService, WorkspaceSecurityError
from app.tools.testing import TestingService, analyze_test_failure

router = APIRouter(prefix="/testing", tags=["testing"])


class RunTestsRequest(BaseModel):
    framework: str = Field(default="auto", max_length=40)
    target: str = Field(default="", max_length=400)
    cwd: str = Field(default="", max_length=200)
    timeout_seconds: float = Field(default=120.0, ge=5.0, le=300.0)
    previous_run_id: str | None = Field(default=None, max_length=64)


class AnalyzeFailureRequest(BaseModel):
    run_id: str = Field(..., min_length=1, max_length=64)
    model: str | None = Field(default=None, max_length=120)


def _testing(request: Request) -> TestingService:
    return request.app.state.testing_service


def _fs(request: Request) -> FilesystemWorkspaceService:
    return request.app.state.fs_service


def _mm(request: Request) -> ModelManager:
    return request.app.state.model_manager


def _require_root(request: Request):
    root = _fs(request).get_active_workspace_root()
    if root is None:
        raise HTTPException(status_code=400, detail="No active workspace directory is open.")
    return root


@router.get("/detect")
def detect_frameworks(request: Request) -> dict[str, Any]:
    root = _require_root(request)
    return _testing(request).detect(root)


@router.post("/run")
async def run_tests(body: RunTestsRequest, request: Request) -> dict[str, Any]:
    root = _require_root(request)
    try:
        return await _testing(request).run_tests(
            root,
            framework=body.framework,
            target=body.target,
            cwd=body.cwd,
            timeout_seconds=body.timeout_seconds,
            previous_run_id=body.previous_run_id,
        )
    except WorkspaceSecurityError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/runs")
def list_test_runs(
    request: Request,
    limit: int = Query(default=20, ge=1, le=30),
) -> dict[str, Any]:
    root = _fs(request).get_active_workspace_root()
    return {"runs": _testing(request).list_runs(workspace_root=root, limit=limit)}


@router.get("/runs/{run_id}")
def get_test_run(run_id: str, request: Request) -> dict[str, Any]:
    try:
        return _testing(request).get_run(run_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/analyze")
async def analyze_failure(body: AnalyzeFailureRequest, request: Request) -> dict[str, Any]:
    root = _require_root(request)
    try:
        run_record = _testing(request).get_run(body.run_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return await analyze_test_failure(
        model_manager=_mm(request),
        run_record=run_record,
        workspace_root=root,
        model=body.model,
    )


@router.post("/clear")
def clear_test_runs(request: Request) -> dict[str, Any]:
    root = _fs(request).get_active_workspace_root()
    removed = _testing(request).clear_runs(workspace_root=root)
    return {"cleared": removed}
