"""FastAPI backend for Offline AI IDE Desktop (Step 2: Hardware Detection & GPU Selection)."""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from db import ConfigStore
from hardware import HardwareDetector, analyze_compatibility

_LOCAL_CLIENTS = frozenset({"127.0.0.1", "::1", "localhost", "testclient"})


class GpuSelectionRequest(BaseModel):
    mode: Literal["auto", "manual", "cpu_only"] = Field(...)
    preferred_gpu_id: str | None = Field(default=None)


def _resolve_db_path() -> Path:
    explicit = os.getenv("OFFLINE_IDE_DB_PATH", "").strip()
    if explicit:
        return Path(explicit).expanduser().resolve()
    data_dir = os.getenv("OFFLINE_IDE_DATA_DIR", "").strip()
    if data_dir:
        return Path(data_dir).expanduser().resolve() / "offline_ai_ide_config.db"
    if os.name == "nt" and os.getenv("APPDATA"):
        return Path(os.environ["APPDATA"]) / "com.local.offline-ai-ide.desktop" / "offline_ai_ide_config.db"
    return Path(__file__).resolve().parent.parent / "data" / "offline_ai_ide_config.db"


def create_app(db_path: Path | None = None) -> FastAPI:
    resolved_db = db_path or _resolve_db_path()
    store = ConfigStore(resolved_db)
    detector = HardwareDetector()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async def _initial_scan() -> None:
            snapshot = await asyncio.to_thread(detector.scan_full)
            store.save_hardware_scan(snapshot)
            app.state.last_scan = snapshot

        # Scan in background so /api/health/live responds immediately on desktop launch.
        app.state.initial_scan_task = asyncio.create_task(_initial_scan())
        yield

    app = FastAPI(
        title="Offline AI IDE Hardware Backend",
        version="0.2.0",
        lifespan=lifespan,
    )
    app.state.store = store
    app.state.detector = detector
    app.state.last_scan = store.load_hardware_scan()

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://127.0.0.1:1420",
            "http://localhost:1420",
            "tauri://localhost",
            "http://tauri.localhost",
            "https://tauri.localhost",
        ],
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "OPTIONS"],
        allow_headers=["*"],
    )

    def _build_payload(snapshot: dict[str, Any]) -> dict[str, Any]:
        sel = store.get_gpu_selection()
        compat = analyze_compatibility(
            snapshot,
            selection_mode=sel["mode"],
            preferred_gpu_id=sel["preferred_gpu_id"],
        )
        return {
            "snapshot": snapshot,
            "last_scan_time": store.get_value("last_hardware_scan_time", ""),
            "gpu_selection": sel,
            "compatibility": compat,
            "db_path": str(store.db_path),
        }

    @app.get("/api/health/live")
    def health_live() -> dict[str, Any]:
        return {"status": "ok", "db_path": str(store.db_path)}

    @app.get("/api/hardware")
    def get_hardware() -> dict[str, Any]:
        snapshot = app.state.last_scan or store.load_hardware_scan()
        if snapshot is None:
            snapshot = detector.scan_full()
            store.save_hardware_scan(snapshot)
            app.state.last_scan = snapshot
        return _build_payload(snapshot)

    @app.post("/api/hardware/scan")
    def rescan_hardware() -> dict[str, Any]:
        snapshot = detector.scan_full()
        store.save_hardware_scan(snapshot)
        app.state.last_scan = snapshot
        return _build_payload(snapshot)

    @app.get("/api/hardware/live")
    def get_hardware_live() -> dict[str, Any]:
        return detector.scan_live(app.state.last_scan)

    @app.get("/api/hardware/gpu-selection")
    def get_gpu_selection() -> dict[str, Any]:
        sel = store.get_gpu_selection()
        snapshot = app.state.last_scan or store.load_hardware_scan()
        compat = (
            analyze_compatibility(
                snapshot,
                selection_mode=sel["mode"],
                preferred_gpu_id=sel["preferred_gpu_id"],
            )
            if snapshot
            else None
        )
        return {"gpu_selection": sel, "compatibility": compat}

    @app.put("/api/hardware/gpu-selection")
    def update_gpu_selection(body: GpuSelectionRequest) -> dict[str, Any]:
        snapshot = app.state.last_scan or store.load_hardware_scan()
        if body.mode == "manual":
            if not body.preferred_gpu_id:
                raise HTTPException(status_code=400, detail="Select a specific GPU when mode is 'manual'.")
            if snapshot is not None:
                valid_ids = {g["id"] for g in snapshot.get("gpus") or []}
                if body.preferred_gpu_id not in valid_ids:
                    raise HTTPException(
                        status_code=404,
                        detail=f"GPU '{body.preferred_gpu_id}' was not found in the detected hardware list.",
                    )
        saved = store.set_gpu_selection(body.mode, body.preferred_gpu_id if body.mode == "manual" else None)
        compat = (
            analyze_compatibility(
                snapshot,
                selection_mode=saved["mode"],
                preferred_gpu_id=saved["preferred_gpu_id"],
            )
            if snapshot
            else None
        )
        return {"gpu_selection": saved, "compatibility": compat}

    @app.post("/api/system/shutdown")
    async def shutdown(request: Request) -> dict[str, Any]:
        client_host = request.client.host if request.client else ""
        if client_host and client_host not in _LOCAL_CLIENTS:
            raise HTTPException(status_code=403, detail="Localhost only.")
        server = getattr(request.app.state, "uvicorn_server", None)
        if server is not None:
            async def _exit() -> None:
                await asyncio.sleep(0.05)
                server.should_exit = True
            asyncio.create_task(_exit())
            return {"status": "shutting_down"}
        return {"status": "ok"}

    return app


app = create_app()
