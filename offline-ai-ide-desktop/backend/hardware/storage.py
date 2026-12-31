"""Real fixed-storage volume detection."""

from __future__ import annotations

import os
from typing import Any

from hardware.cpu import _run_ps_json

try:
    import psutil
except ImportError:  # pragma: no cover
    psutil = None  # type: ignore[assignment]


def detect_storage() -> dict[str, Any]:
    """Return real fixed disk drives with capacity and free space."""
    drives: list[dict[str, Any]] = []
    errors: list[str] = []

    if os.name == "nt":
        cim = _run_ps_json(
            "Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3' | "
            "Select-Object DeviceID,VolumeName,FileSystem,Size,FreeSpace | "
            "ConvertTo-Json -Compress"
        )
        items = [cim] if isinstance(cim, dict) else (cim if isinstance(cim, list) else [])
        for d in items:
            if not isinstance(d, dict):
                continue
            size = int(d["Size"]) if d.get("Size") is not None else None
            free = int(d["FreeSpace"]) if d.get("FreeSpace") is not None else None
            used = (size - free) if (size is not None and free is not None) else None
            pct = round((used / size) * 100.0, 1) if (used is not None and size and size > 0) else None
            drives.append(
                {
                    "device": str(d.get("DeviceID") or "").strip(),
                    "label": str(d.get("VolumeName") or "").strip() or "Local Disk",
                    "filesystem": str(d.get("FileSystem") or "Unknown"),
                    "total_bytes": size,
                    "free_bytes": free,
                    "used_bytes": used,
                    "used_percent": pct,
                }
            )
        if drives:
            return {"drives": drives, "source": "Win32_LogicalDisk", "errors": errors}
        errors.append("Win32_LogicalDisk returned no fixed drives.")

    if psutil is not None:
        try:
            for part in psutil.disk_partitions(all=False):
                try:
                    usage = psutil.disk_usage(part.mountpoint)
                except OSError:
                    continue
                drives.append(
                    {
                        "device": part.device or part.mountpoint,
                        "label": part.mountpoint,
                        "filesystem": part.fstype or "Unknown",
                        "total_bytes": int(usage.total),
                        "free_bytes": int(usage.free),
                        "used_bytes": int(usage.used),
                        "used_percent": round(float(usage.percent), 1),
                    }
                )
        except Exception as exc:
            errors.append(f"psutil storage error: {exc}")

    return {"drives": drives, "source": "psutil" if drives else "unavailable", "errors": errors}
