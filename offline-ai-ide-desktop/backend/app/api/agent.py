"""HTTP API routes for Ask, Plan, and Agent orchestration runs."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.agent import AgentRunManager, OperatingMode, get_tool_catalog
from app.agent.orchestrator import DEFAULT_MAX_ITERATIONS

router = APIRouter(prefix="/agent", tags=["agent"])


class StartAgentRunRequest(BaseModel):
    task: str = Field(..., min_length=1, max_length=12_000)
    mode: OperatingMode = Field(default="agent")
    model: str | None = Field(default=None)
    max_iterations: int = Field(default=DEFAULT_MAX_ITERATIONS, ge=1, le=30)
    auto_approve: bool = Field(default=False)


class ResolveApprovalRequest(BaseModel):
    approval_id: str = Field(..., min_length=1)
    decision: Literal["approve", "approve_run", "deny"]


class ApprovePlanRequest(BaseModel):
    execute: bool = Field(default=True)


def _manager(request: Request) -> AgentRunManager:
    return request.app.state.agent_manager


@router.get("/tools")
def list_agent_tools() -> dict[str, Any]:
    return {"tools": get_tool_catalog()}


@router.get("/runs")
def list_agent_runs(request: Request) -> dict[str, Any]:
    return {"runs": _manager(request).list_runs()}


@router.get("/runs/{run_id}")
def get_agent_run(run_id: str, request: Request) -> dict[str, Any]:
    try:
        return _manager(request).get_run(run_id).to_dict(include_logs=True)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/run")
async def start_agent_run(
    body: StartAgentRunRequest,
    request: Request,
) -> StreamingResponse:
    """Start an Ask, Plan, or Agent orchestration run streaming NDJSON events."""
    manager = _manager(request)

    async def stream() -> AsyncIterator[bytes]:
        async for event in manager.execute_run(
            task=body.task,
            mode=body.mode,
            model=body.model,
            max_iterations=body.max_iterations,
            auto_approve=body.auto_approve,
        ):
            if await request.is_disconnected():
                run_id = event.get("run_id")
                if isinstance(run_id, str):
                    try:
                        manager.cancel_run(run_id)
                    except KeyError:
                        pass
                break
            yield (json.dumps(event) + "\n").encode("utf-8")

    return StreamingResponse(
        stream(),
        media_type="application/x-ndjson",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/runs/{run_id}/pause")
def pause_agent_run(run_id: str, request: Request) -> dict[str, Any]:
    try:
        return _manager(request).pause_run(run_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/runs/{run_id}/resume")
def resume_agent_run(run_id: str, request: Request) -> dict[str, Any]:
    try:
        return _manager(request).resume_run(run_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/runs/{run_id}/approve-plan")
def approve_agent_plan(
    run_id: str,
    body: ApprovePlanRequest,
    request: Request,
) -> dict[str, Any]:
    try:
        return _manager(request).approve_plan(run_id, execute=body.execute)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/runs/{run_id}/approve")
def approve_tool_call(
    run_id: str,
    body: ResolveApprovalRequest,
    request: Request,
) -> dict[str, Any]:
    try:
        return _manager(request).resolve_approval(run_id, body.approval_id, body.decision)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/runs/{run_id}/cancel")
def cancel_agent_run(run_id: str, request: Request) -> dict[str, Any]:
    try:
        return _manager(request).cancel_run(run_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
