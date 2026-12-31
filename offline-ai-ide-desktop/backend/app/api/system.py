"""System lifecycle endpoints for standalone desktop shell coordination."""

from __future__ import annotations

import asyncio
import os
import time
from typing import Any

from fastapi import APIRouter, HTTPException, Request

router = APIRouter(prefix="/system", tags=["system"])

_STARTED_AT = time.time()
_LOCAL_CLIENTS = frozenset({"127.0.0.1", "::1", "localhost", "testclient"})


@router.get("/status")
async def get_system_status(request: Request) -> dict[str, Any]:
    """Report backend runtime metadata, PID, persistence paths, and Ollama status."""
    settings = request.app.state.settings
    database = request.app.state.database
    model_manager = request.app.state.model_manager
    terminal_manager = request.app.state.terminal_manager

    ollama_status = await model_manager.get_status()
    return {
        "pid": os.getpid(),
        "uptime_seconds": round(max(0.0, time.time() - _STARTED_AT), 2),
        "app_name": settings.app_name,
        "version": settings.app_version,
        "offline_mode": settings.offline_mode,
        "host": settings.host,
        "port": settings.port,
        "data_dir": str(settings.db_path.parent),
        "db_path": str(database.db_path),
        "ollama_base_url": settings.ollama_base_url,
        "ollama_running": bool(ollama_status.get("provider", {}).get("running", False)),
        "ollama_installed": bool(ollama_status.get("provider", {}).get("installed", False)),
        "active_terminal_sessions": len(terminal_manager.list_sessions()),
        "managed_shutdown_available": getattr(request.app.state, "uvicorn_server", None) is not None,
    }


@router.post("/shutdown")
async def request_graceful_shutdown(request: Request) -> dict[str, Any]:
    """Gracefully shut down active terminals, flush SQLite, and exit the backend server.

    Restricted strictly to loopback clients.
    """
    client_host = request.client.host if request.client else ""
    if client_host and client_host not in _LOCAL_CLIENTS:
        raise HTTPException(status_code=403, detail="Shutdown endpoint accepts localhost requests only.")

    terminal_manager = request.app.state.terminal_manager
    audit_logger = getattr(request.app.state, "audit_logger", None)
    database = request.app.state.database

    if audit_logger is not None:
        audit_logger.record(
            "backend_shutdown_requested",
            severity="info",
            message="Graceful backend shutdown requested by desktop shell.",
            actor="desktop_shell",
        )

    await terminal_manager.shutdown_all()

    # Best-effort WAL checkpoint before process exit.
    try:
        with database.connect() as conn:
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
    except Exception:
        pass

    server = getattr(request.app.state, "uvicorn_server", None)
    if server is not None:
        async def _signal_exit() -> None:
            await asyncio.sleep(0.05)
            server.should_exit = True

        asyncio.create_task(_signal_exit())
        return {"status": "shutting_down", "pid": os.getpid()}

    return {"status": "cleaned_up", "pid": os.getpid()}
