"""Multi-vendor real GPU detection (NVIDIA NVML/nvidia-smi, AMD, Intel).

Never fabricates VRAM, utilisation, driver versions, or CUDA availability.
Distinguishes dedicated VRAM from shared system memory honestly.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from typing import Any

from hardware.cpu import _run_ps_json

_VIRTUAL_ADAPTER_RE = re.compile(
    r"(microsoft basic display|microsoft remote display|indirect display|parsec|citrix|vmware|virtualbox|splashtop|teamviewer)",
    re.IGNORECASE,
)


def _normalize_vendor(raw_name: str, raw_compat: str) -> str:
    combined = f"{raw_name} {raw_compat}".lower()
    if "nvidia" in combined or "geforce" in combined or "rtx" in combined or "gtx" in combined or "quadro" in combined:
        return "NVIDIA"
    if "amd" in combined or "radeon" in combined or "advanced micro devices" in combined:
        return "AMD"
    if "intel" in combined or "arc" in combined or "iris" in combined or "uhd graphics" in combined:
        return "Intel"
    return raw_compat.strip() or "Unknown"


def _infer_architecture(vendor: str, model: str, compute_cap: str | None = None) -> str | None:
    low = model.lower()
    if vendor == "NVIDIA":
        if compute_cap:
            cc_map = {
                "12.": "Blackwell",
                "9.0": "Hopper",
                "8.9": "Ada Lovelace",
                "8.6": "Ampere",
                "8.0": "Ampere",
                "7.5": "Turing",
                "7.0": "Volta",
                "6.": "Pascal",
            }
            for prefix, arch in cc_map.items():
                if compute_cap.startswith(prefix):
                    return f"{arch} (sm_{compute_cap.replace('.', '')})"
        if "rtx 50" in low:
            return "Blackwell"
        if "rtx 40" in low:
            return "Ada Lovelace"
        if "rtx 30" in low:
            return "Ampere"
        if "rtx 20" in low or "gtx 16" in low:
            return "Turing"
        return None

    if vendor == "Intel":
        if "uhd graphics 730" in low or "uhd graphics 770" in low or "uhd graphics 750" in low:
            return "Intel Xe-LP (Gen12 Integrated)"
        if "arc b" in low:
            return "Intel Battlemage (Xe2)"
        if "arc a" in low:
            return "Intel Alchemist (Xe-HPG)"
        if "iris xe" in low:
            return "Intel Xe-LP (Integrated)"
        return None

    if vendor == "AMD":
        if "rx 90" in low:
            return "RDNA 4"
        if "rx 7" in low:
            return "RDNA 3"
        if "rx 6" in low:
            return "RDNA 2"
        if "rx 5" in low:
            return "RDNA 1"
        return None

    return None


def _is_integrated_gpu(vendor: str, model: str, dedicated_bytes: int | None) -> bool:
    low = model.lower()
    if vendor == "Intel" and any(k in low for k in ("uhd graphics", "hd graphics", "iris")):
        return True
    if vendor == "AMD" and any(k in low for k in ("radeon(tm) graphics", "vega 8", "vega 7", "vega 3", "780m", "760m", "680m")):
        return True
    if dedicated_bytes is not None and dedicated_bytes == 0:
        return True
    return False


def _detect_nvidia_nvml() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Attempt real NVIDIA detection via NVML (pynvml)."""
    meta: dict[str, Any] = {"nvml_available": False, "nvml_error": None}
    try:
        import pynvml  # type: ignore[import-not-found]
    except ImportError:
        meta["nvml_error"] = "NVML Python bindings (pynvml) not installed."
        return [], meta

    try:
        pynvml.nvmlInit()
        meta["nvml_available"] = True
        driver = pynvml.nvmlSystemGetDriverVersion()
        if isinstance(driver, bytes):
            driver = driver.decode("utf-8", errors="replace")
        count = pynvml.nvmlDeviceGetCount()
        gpus: list[dict[str, Any]] = []
        for idx in range(count):
            handle = pynvml.nvmlDeviceGetHandleByIndex(idx)
            name = pynvml.nvmlDeviceGetName(handle)
            if isinstance(name, bytes):
                name = name.decode("utf-8", errors="replace")
            mem = pynvml.nvmlDeviceGetMemoryInfo(handle)
            try:
                util = pynvml.nvmlDeviceGetUtilizationRates(handle)
                gpu_util = float(util.gpu)
            except Exception:
                gpu_util = None
            try:
                cc_major, cc_minor = pynvml.nvmlDeviceGetCudaComputeCapability(handle)
                compute_cap = f"{cc_major}.{cc_minor}"
            except Exception:
                compute_cap = None
            vram_util_pct = round((mem.used / mem.total) * 100.0, 1) if mem.total > 0 else None
            gpus.append(
                {
                    "name": str(name).strip(),
                    "vendor": "NVIDIA",
                    "dedicated_vram_bytes": int(mem.total),
                    "used_vram_bytes": int(mem.used),
                    "free_vram_bytes": int(mem.free),
                    "vram_utilisation_percent": vram_util_pct,
                    "gpu_utilisation_percent": gpu_util,
                    "driver_version": str(driver),
                    "compute_capability": compute_cap,
                    "cuda_available": True,
                    "source": "nvml",
                }
            )
        pynvml.nvmlShutdown()
        return gpus, meta
    except Exception as exc:
        meta["nvml_error"] = f"NVML initialization failed: {exc}"
        return [], meta


def _detect_nvidia_smi() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Attempt real NVIDIA detection via nvidia-smi CLI."""
    smi_path = shutil.which("nvidia-smi")
    meta: dict[str, Any] = {"nvidia_smi_available": smi_path is not None, "nvidia_smi_path": smi_path, "nvidia_smi_error": None}
    if not smi_path:
        meta["nvidia_smi_error"] = "nvidia-smi utility not found on PATH."
        return [], meta

    try:
        proc = subprocess.run(
            [
                smi_path,
                "--query-gpu=name,memory.total,memory.used,memory.free,utilization.gpu,driver_version",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=6,
            check=False,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        if proc.returncode != 0:
            meta["nvidia_smi_error"] = proc.stderr.strip() or f"nvidia-smi exited with code {proc.returncode}."
            return [], meta

        gpus: list[dict[str, Any]] = []
        for line in proc.stdout.splitlines():
            parts = [p.strip() for p in line.split(",")]
            if len(parts) < 6:
                continue
            def _opt_float(val: str) -> float | None:
                try:
                    return float(val)
                except ValueError:
                    return None

            tot_mb = _opt_float(parts[1])
            used_mb = _opt_float(parts[2])
            free_mb = _opt_float(parts[3])
            util_pct = _opt_float(parts[4])
            tot_b = int(tot_mb * 1024 * 1024) if tot_mb is not None else None
            used_b = int(used_mb * 1024 * 1024) if used_mb is not None else None
            free_b = int(free_mb * 1024 * 1024) if free_mb is not None else None
            vram_pct = round((used_b / tot_b) * 100.0, 1) if (used_b is not None and tot_b and tot_b > 0) else None
            gpus.append(
                {
                    "name": parts[0],
                    "vendor": "NVIDIA",
                    "dedicated_vram_bytes": tot_b,
                    "used_vram_bytes": used_b,
                    "free_vram_bytes": free_b,
                    "vram_utilisation_percent": vram_pct,
                    "gpu_utilisation_percent": util_pct,
                    "driver_version": parts[5] or None,
                    "compute_capability": None,
                    "cuda_available": True,
                    "source": "nvidia-smi",
                }
            )
        return gpus, meta
    except Exception as exc:
        meta["nvidia_smi_error"] = f"nvidia-smi failed: {exc}"
        return [], meta


def _detect_windows_registry_vram() -> dict[str, int]:
    """Read 64-bit HardwareInformation.qwMemorySize from Windows Display class registry.

    Fixes the 32-bit 4 GB ceiling on WMI Win32_VideoController.AdapterRAM.
    """
    if os.name != "nt":
        return {}
    data = _run_ps_json(
        r"$out = @{}; "
        r"Get-ItemProperty -Path 'HKLM:\SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}\0*' -ErrorAction SilentlyContinue | "
        r"ForEach-Object { "
        r"  $desc = $_.DriverDesc; "
        r"  $mem = $_.'HardwareInformation.qwMemorySize'; "
        r"  if (-not $mem) { $mem = $_.'HardwareInformation.MemorySize' }; "
        r"  if ($desc -and $mem -is [ValueType]) { $out[$desc] = [int64]$mem } "
        r"}; "
        r"$out | ConvertTo-Json -Compress"
    )
    if not isinstance(data, dict):
        return {}
    out: dict[str, int] = {}
    for k, v in data.items():
        try:
            out[str(k).strip().lower()] = int(v)
        except (TypeError, ValueError):
            continue
    return out


def _detect_windows_gpu_perf() -> tuple[float | None, int | None, int | None]:
    """Read live Windows GPU Engine utilisation & Adapter Memory counters (best-effort)."""
    if os.name != "nt":
        return None, None, None
    data = _run_ps_json(
        "$res = @{ util = $null; ded = $null; shr = $null }; "
        "try { "
        "  $eng = (Get-Counter '\\GPU Engine(*engtype_3D)\\Utilization Percentage' -ErrorAction Stop).CounterSamples | Measure-Object -Property CookedValue -Sum; "
        "  if ($eng.Count -gt 0) { $res.util = [math]::Min(100.0, [math]::Round($eng.Sum, 1)) } "
        "} catch {}; "
        "try { "
        "  $dm = (Get-Counter '\\GPU Adapter Memory(*)\\Dedicated Usage' -ErrorAction Stop).CounterSamples | Measure-Object -Property CookedValue -Maximum; "
        "  if ($dm.Count -gt 0) { $res.ded = [int64]$dm.Maximum } "
        "} catch {}; "
        "try { "
        "  $sm = (Get-Counter '\\GPU Adapter Memory(*)\\Shared Usage' -ErrorAction Stop).CounterSamples | Measure-Object -Property CookedValue -Maximum; "
        "  if ($sm.Count -gt 0) { $res.shr = [int64]$sm.Maximum } "
        "} catch {}; "
        "$res | ConvertTo-Json -Compress",
        timeout=6.0,
    )
    if not isinstance(data, dict):
        return None, None, None
    util = float(data["util"]) if data.get("util") is not None else None
    ded = int(data["ded"]) if data.get("ded") is not None else None
    shr = int(data["shr"]) if data.get("shr") is not None else None
    return util, ded, shr


def detect_gpus(total_ram_bytes: int | None = None) -> dict[str, Any]:
    """Detect all real NVIDIA, AMD, and Intel GPUs with honest diagnostics."""
    diagnostics: dict[str, Any] = {}
    errors: list[str] = []

    nvml_gpus, nvml_meta = _detect_nvidia_nvml()
    smi_gpus, smi_meta = _detect_nvidia_smi()
    diagnostics.update(nvml_meta)
    diagnostics.update(smi_meta)

    nvidia_by_name: dict[str, dict[str, Any]] = {}
    for src_list in (smi_gpus, nvml_gpus):
        for g in src_list:
            nvidia_by_name[g["name"].lower()] = g

    gpus: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    shared_limit_bytes = int(total_ram_bytes * 0.5) if (os.name == "nt" and total_ram_bytes) else None

    if os.name == "nt":
        reg_vram = _detect_windows_registry_vram()
        perf_util, perf_ded_used, perf_shr_used = _detect_windows_gpu_perf()
        cim = _run_ps_json(
            "Get-CimInstance Win32_VideoController | "
            "Select-Object Name,AdapterCompatibility,DriverVersion,AdapterRAM,VideoProcessor,Status | "
            "ConvertTo-Json -Compress"
        )
        items = [cim] if isinstance(cim, dict) else (cim if isinstance(cim, list) else [])
        for raw in items:
            if not isinstance(raw, dict):
                continue
            name = str(raw.get("Name") or "").strip()
            if not name or _VIRTUAL_ADAPTER_RE.search(name):
                continue
            compat = str(raw.get("AdapterCompatibility") or "").strip()
            vendor = _normalize_vendor(name, compat)
            driver_version = str(raw.get("DriverVersion") or "").strip() or None
            driver_status = str(raw.get("Status") or "Unknown").strip()
            seen_names.add(name.lower())

            # Merge richer NVIDIA NVML/nvidia-smi telemetry when available
            nv_match = nvidia_by_name.get(name.lower())
            if nv_match:
                dedicated_b = nv_match["dedicated_vram_bytes"]
                used_vram_b = nv_match["used_vram_bytes"]
                vram_util = nv_match["vram_utilisation_percent"]
                gpu_util = nv_match["gpu_utilisation_percent"]
                cuda_avail = True
                compute_cap = nv_match["compute_capability"]
                driver_version = nv_match["driver_version"] or driver_version
                source = nv_match["source"]
                is_integrated = False
            else:
                raw_ram = int(raw["AdapterRAM"]) if raw.get("AdapterRAM") is not None else None
                reg_ram = reg_vram.get(name.lower())
                candidate_vram = reg_ram if (reg_ram is not None and reg_ram > 0) else raw_ram
                is_integrated = _is_integrated_gpu(vendor, name, candidate_vram)
                if is_integrated:
                    # Windows reports shared system memory under AdapterRAM for integrated GPUs.
                    dedicated_b = 0
                    used_vram_b = perf_shr_used if perf_shr_used is not None else perf_ded_used
                else:
                    dedicated_b = candidate_vram if (candidate_vram and candidate_vram > 0) else None
                    used_vram_b = perf_ded_used
                vram_util = (
                    round((used_vram_b / dedicated_b) * 100.0, 1)
                    if (used_vram_b is not None and dedicated_b and dedicated_b > 0)
                    else None
                )
                gpu_util = perf_util
                cuda_avail = False
                compute_cap = None
                source = "Win32_VideoController"

            if not driver_version:
                errors.append(f"Driver version unavailable for GPU '{name}'.")

            if vendor == "NVIDIA" and cuda_avail:
                accel_status = "CUDA Acceleration Available"
                compatible = True
                tier = "cuda"
            elif vendor == "NVIDIA" and not cuda_avail:
                accel_status = "NVIDIA GPU detected, but NVML/nvidia-smi unavailable (check driver)"
                compatible = False
                tier = "driver_missing"
            elif vendor == "AMD" and not is_integrated and (dedicated_b or 0) >= 4 * 1024**3:
                accel_status = "Compatible via Vulkan / DirectML / ROCm (where supported)"
                compatible = True
                tier = "discrete_amd"
            elif vendor == "Intel" and not is_integrated and (dedicated_b or 0) >= 4 * 1024**3:
                accel_status = "Compatible via Vulkan / DirectML / Intel oneAPI"
                compatible = True
                tier = "discrete_intel"
            elif is_integrated:
                accel_status = "Integrated GPU — limited acceleration (uses shared system RAM; CPU offload expected)"
                compatible = True
                tier = "integrated"
            else:
                accel_status = "Unknown acceleration compatibility"
                compatible = False
                tier = "unknown"

            gpus.append(
                {
                    "id": f"gpu-{len(gpus)}",
                    "vendor": vendor,
                    "name": name,
                    "is_integrated": is_integrated,
                    "dedicated_vram_bytes": dedicated_b,
                    "shared_memory_bytes": shared_limit_bytes,
                    "used_vram_bytes": used_vram_b,
                    "gpu_utilisation_percent": gpu_util,
                    "vram_utilisation_percent": vram_util,
                    "driver_version": driver_version,
                    "driver_status": driver_status,
                    "architecture": _infer_architecture(vendor, name, compute_cap),
                    "cuda_available": cuda_avail,
                    "compatible": compatible,
                    "acceleration_tier": tier,
                    "acceleration_status": accel_status,
                    "source": source,
                }
            )

    # Include any NVIDIA GPUs reported by NVML/nvidia-smi not listed by CIM (e.g., Linux or headless)
    for key, nv in nvidia_by_name.items():
        if key in seen_names:
            continue
        gpus.append(
            {
                "id": f"gpu-{len(gpus)}",
                "vendor": "NVIDIA",
                "name": nv["name"],
                "is_integrated": False,
                "dedicated_vram_bytes": nv["dedicated_vram_bytes"],
                "shared_memory_bytes": shared_limit_bytes,
                "used_vram_bytes": nv["used_vram_bytes"],
                "gpu_utilisation_percent": nv["gpu_utilisation_percent"],
                "vram_utilisation_percent": nv["vram_utilisation_percent"],
                "driver_version": nv["driver_version"],
                "driver_status": "OK",
                "architecture": _infer_architecture("NVIDIA", nv["name"], nv["compute_capability"]),
                "cuda_available": True,
                "compatible": True,
                "acceleration_tier": "cuda",
                "acceleration_status": "CUDA Acceleration Available",
                "source": nv["source"],
            }
        )

    if not gpus:
        errors.append("No compatible physical GPU was detected on this machine. CPU-only mode will be used.")

    return {
        "gpus": gpus,
        "count": len(gpus),
        "diagnostics": diagnostics,
        "errors": errors,
    }
