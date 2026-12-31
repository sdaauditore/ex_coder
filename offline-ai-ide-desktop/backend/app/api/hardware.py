"""FastAPI router for Step 2 real hardware detection and persistent GPU selection."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from hardware import analyze_compatibility

router = APIRouter(prefix="/hardware", tags=["hardware"])


class GpuSelectionRequest(BaseModel):
    mode: Literal["auto", "manual", "cpu_only"] = Field(...)
    preferred_gpu_id: str | None = Field(default=None)


def _build_payload(request: Request, snapshot: dict[str, Any]) -> dict[str, Any]:
    store = request.app.state.hw_store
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


@router.get("")
def get_hardware(request: Request) -> dict[str, Any]:
    store = request.app.state.hw_store
    detector = request.app.state.hw_detector
    snapshot = getattr(request.app.state, "last_hw_scan", None) or store.load_hardware_scan()
    if snapshot is None:
        snapshot = detector.scan_full()
        store.save_hardware_scan(snapshot)
        request.app.state.last_hw_scan = snapshot
    return _build_payload(request, snapshot)


@router.post("/scan")
def rescan_hardware(request: Request) -> dict[str, Any]:
    store = request.app.state.hw_store
    detector = request.app.state.hw_detector
    snapshot = detector.scan_full()
    store.save_hardware_scan(snapshot)
    request.app.state.last_hw_scan = snapshot
    return _build_payload(request, snapshot)


@router.get("/live")
def get_hardware_live(request: Request) -> dict[str, Any]:
    detector = request.app.state.hw_detector
    return detector.scan_live(getattr(request.app.state, "last_hw_scan", None))


@router.get("/gpu-selection")
def get_gpu_selection(request: Request) -> dict[str, Any]:
    store = request.app.state.hw_store
    sel = store.get_gpu_selection()
    snapshot = getattr(request.app.state, "last_hw_scan", None) or store.load_hardware_scan()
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


@router.put("/gpu-selection")
def update_gpu_selection(body: GpuSelectionRequest, request: Request) -> dict[str, Any]:
    store = request.app.state.hw_store
    snapshot = getattr(request.app.state, "last_hw_scan", None) or store.load_hardware_scan()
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
