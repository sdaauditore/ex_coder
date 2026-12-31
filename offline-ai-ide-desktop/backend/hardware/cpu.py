"""Real CPU manufacturer, model, core count, and live utilisation detection."""

from __future__ import annotations

import json
import os
import platform
import subprocess
from typing import Any

try:
    import psutil
except ImportError:  # pragma: no cover
    psutil = None  # type: ignore[assignment]


def _run_ps_json(script: str, timeout: float = 8.0) -> Any | None:
    if os.name != "nt":
        return None
    for shell in ("pwsh", "powershell"):
        try:
            proc = subprocess.run(
                [shell, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", script],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                check=False,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                return json.loads(proc.stdout)
        except Exception:
            continue
    return None


def _normalize_manufacturer(raw: str) -> str:
    low = raw.lower()
    if "intel" in low or "genuineintel" in low:
        return "Intel"
    if "amd" in low or "authenticamd" in low:
        return "AMD"
    if "apple" in low:
        return "Apple"
    if "qualcomm" in low:
        return "Qualcomm"
    return raw.strip() or "Unknown"


def detect_cpu(*, include_live_usage: bool = True) -> dict[str, Any]:
    """Detect real CPU metadata and current utilisation without mock values."""
    manufacturer: str | None = None
    model: str | None = None
    physical_cores: int | None = None
    logical_processors: int | None = os.cpu_count()
    utilisation_percent: float | None = None
    errors: list[str] = []

    if psutil is not None:
        try:
            physical_cores = psutil.cpu_count(logical=False)
            logical_processors = psutil.cpu_count(logical=True) or logical_processors
            if include_live_usage:
                utilisation_percent = round(float(psutil.cpu_percent(interval=0.25)), 1)
        except Exception as exc:
            errors.append(f"psutil CPU error: {exc}")

    if os.name == "nt":
        cim = _run_ps_json(
            "Get-CimInstance Win32_Processor | "
            "Select-Object Manufacturer,Name,NumberOfCores,NumberOfLogicalProcessors,LoadPercentage | "
            "ConvertTo-Json -Compress"
        )
        if isinstance(cim, list) and cim:
            cim = cim[0]
        if isinstance(cim, dict):
            manufacturer = _normalize_manufacturer(str(cim.get("Manufacturer") or ""))
            raw_name = str(cim.get("Name") or "").strip()
            if raw_name:
                model = " ".join(raw_name.split())
            if physical_cores is None and cim.get("NumberOfCores") is not None:
                physical_cores = int(cim["NumberOfCores"])
            if logical_processors is None and cim.get("NumberOfLogicalProcessors") is not None:
                logical_processors = int(cim["NumberOfLogicalProcessors"])
            if utilisation_percent is None and cim.get("LoadPercentage") is not None:
                utilisation_percent = round(float(cim["LoadPercentage"]), 1)
        else:
            errors.append("Win32_Processor CIM query returned no data.")
    else:
        raw_proc = platform.processor().strip()
        if raw_proc:
            model = raw_proc
            manufacturer = _normalize_manufacturer(raw_proc)

    if not model:
        fallback = platform.processor().strip()
        if fallback:
            model = fallback
    if not manufacturer and model:
        manufacturer = _normalize_manufacturer(model)

    return {
        "manufacturer": manufacturer or "Unknown",
        "model": model or "Unknown CPU",
        "physical_cores": physical_cores,
        "logical_processors": logical_processors,
        "utilisation_percent": utilisation_percent,
        "architecture": platform.machine() or "Unknown",
        "errors": errors,
    }
