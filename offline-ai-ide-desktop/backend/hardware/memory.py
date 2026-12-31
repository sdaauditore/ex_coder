"""Real system RAM detection (total, available, used)."""

from __future__ import annotations

import os
from typing import Any

from hardware.cpu import _run_ps_json

try:
    import psutil
except ImportError:  # pragma: no cover
    psutil = None  # type: ignore[assignment]


def detect_memory() -> dict[str, Any]:
    """Return actual host RAM capacity and live usage metrics."""
    errors: list[str] = []
    if psutil is not None:
        try:
            vm = psutil.virtual_memory()
            return {
                "total_bytes": int(vm.total),
                "available_bytes": int(vm.available),
                "used_bytes": int(vm.total - vm.available),
                "used_percent": round(float(vm.percent), 1),
                "source": "psutil",
                "errors": errors,
            }
        except Exception as exc:
            errors.append(f"psutil memory error: {exc}")

    if os.name == "nt":
        cim = _run_ps_json(
            "Get-CimInstance Win32_OperatingSystem | "
            "Select-Object TotalVisibleMemorySize,FreePhysicalMemory | "
            "ConvertTo-Json -Compress"
        )
        if isinstance(cim, dict):
            total_kb = cim.get("TotalVisibleMemorySize")
            free_kb = cim.get("FreePhysicalMemory")
            if total_kb is not None and free_kb is not None:
                total_b = int(total_kb) * 1024
                avail_b = int(free_kb) * 1024
                used_b = max(0, total_b - avail_b)
                pct = round((used_b / total_b) * 100.0, 1) if total_b > 0 else None
                return {
                    "total_bytes": total_b,
                    "available_bytes": avail_b,
                    "used_bytes": used_b,
                    "used_percent": pct,
                    "source": "Win32_OperatingSystem",
                    "errors": errors,
                }
        errors.append("Win32_OperatingSystem memory query failed.")

    return {
        "total_bytes": None,
        "available_bytes": None,
        "used_bytes": None,
        "used_percent": None,
        "source": "unavailable",
        "errors": errors or ["Memory metrics could not be read on this system."],
    }
