"""HTTP API routes for local AI model management (Ollama + extensible providers)."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.models.base import ModelNotFoundError, ProviderError, ProviderUnavailableError
from app.models.catalog import SUGGESTED_MODELS
from app.models.manager import ModelManager

router = APIRouter(prefix="/models", tags=["models"])


class SetDefaultModelRequest(BaseModel):
    model: str | None = Field(default=None, description="Model name/tag, or null to clear.")
    provider: str | None = Field(default=None, description="Optional provider ID (e.g. ollama).")


class PullModelRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=200, description="Model tag to download (e.g. qwen2.5-coder:1.5b).")
    provider: str | None = Field(default=None)


def _get_manager(request: Request) -> ModelManager:
    return request.app.state.model_manager


@router.get("/status")
async def get_models_status(
    request: Request,
    provider: str | None = Query(default=None),
) -> dict[str, Any]:
    """Return provider installation/running status, default model, and generation state."""
    manager = _get_manager(request)
    try:
        return await manager.get_status(provider_id=provider)
    except ProviderError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("")
async def list_installed_models(
    request: Request,
    provider: str | None = Query(default=None),
) -> dict[str, Any]:
    """Read installed models dynamically from the local inference engine."""
    manager = _get_manager(request)
    try:
        return await manager.list_models(provider_id=provider)
    except ProviderUnavailableError as exc:
        status = await manager.get_status(provider_id=provider)
        return {
            **status,
            "models": [],
            "error": str(exc),
        }
    except ProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get("/catalog")
def get_suggested_catalog() -> dict[str, Any]:
    """Return curated model download suggestions (never treated as installed)."""
    return {"suggestions": SUGGESTED_MODELS}


@router.put("/default")
async def set_default_model(
    body: SetDefaultModelRequest,
    request: Request,
) -> dict[str, Any]:
    """Persist the user's default local model in SQLite without restarting."""
    manager = _get_manager(request)
    try:
        return manager.set_default_model(body.model, provider_id=body.provider)
    except ProviderError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/pull")
async def pull_model(
    body: PullModelRequest,
    request: Request,
) -> StreamingResponse:
    """Stream NDJSON download progress while pulling a model via Ollama."""
    manager = _get_manager(request)

    async def event_stream() -> AsyncIterator[bytes]:
        try:
            async for event in manager.pull_model(body.name, provider_id=body.provider):
                if await request.is_disconnected():
                    break
                yield (json.dumps(event.to_dict()) + "\n").encode("utf-8")
        except ProviderError as exc:
            err_payload = {"status": "error", "done": True, "error": str(exc)}
            yield (json.dumps(err_payload) + "\n").encode("utf-8")

    return StreamingResponse(
        event_stream(),
        media_type="application/x-ndjson",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.delete("/{model_name:path}")
async def delete_model(
    model_name: str,
    request: Request,
    provider: str | None = Query(default=None),
) -> dict[str, Any]:
    """Remove an installed model from the local inference engine."""
    manager = _get_manager(request)
    try:
        return await manager.delete_model(model_name, provider_id=provider)
    except ModelNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ProviderUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
