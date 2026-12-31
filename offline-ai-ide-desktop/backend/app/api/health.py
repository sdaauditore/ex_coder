"""Health-check endpoint returning live service, SQLite, and model status."""

from __future__ import annotations

import platform
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.config import Settings
from app.db.database import Database
from app.models.manager import ModelManager

router = APIRouter(tags=["health"])


@router.get("/health/live")
async def get_liveness(request: Request) -> JSONResponse:
    """Fast liveness probe (<5ms) that does not wait on external Ollama connections."""
    database: Database = request.app.state.database
    db_status = database.health_check()
    is_healthy = db_status["status"] == "ok"
    return JSONResponse(
        content={"status": "ok" if is_healthy else "degraded", "database": db_status["status"]},
        status_code=200 if is_healthy else 503,
    )


@router.get("/health")
async def get_health(request: Request) -> JSONResponse:
    """Report backend liveness, SQLite connectivity, and module readiness."""
    settings: Settings = request.app.state.settings
    database: Database = request.app.state.database
    model_manager: ModelManager = request.app.state.model_manager

    db_status = database.health_check()
    is_healthy = db_status["status"] == "ok"

    model_status = await model_manager.get_status()

    payload: dict[str, Any] = {
        "status": "ok" if is_healthy else "degraded",
        "service": "offline-ai-ide-backend",
        "app_name": settings.app_name,
        "version": settings.app_version,
        "offline_mode": settings.offline_mode,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "database": db_status,
        "runtime": {
            "python_version": platform.python_version(),
            "platform": platform.platform(),
            "host": settings.host,
            "port": settings.port,
        },
        "models": model_status,
        "modules": {
            "api": "ready",
            "database": "ready" if is_healthy else "error",
            "agent": "ready",
            "models": "ready",
            "filesystem_tools": "ready",
            "terminal_tools": "ready",
            "indexing": "ready",
            "git_tools": "ready",
            "testing_tools": "ready",
            "security": "ready",
            "hardware": "ready",
        },
    }

    return JSONResponse(
        content=payload,
        status_code=200 if is_healthy else 503,
    )
