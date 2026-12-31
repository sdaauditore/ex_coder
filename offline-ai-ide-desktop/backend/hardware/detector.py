"""Full hardware scan orchestrator and realistic AI inference compatibility analyzer."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from hardware.cpu import detect_cpu
from hardware.gpu import detect_gpus
from hardware.memory import detect_memory
from hardware.storage import detect_storage
from hardware.system import detect_system

GIB = 1024**3


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def select_best_gpu(gpus: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Rank detected GPUs and pick the best compatible accelerator."""
    compatible = [g for g in gpus if g.get("compatible")]
    if not compatible:
        return None

    def score(g: dict[str, Any]) -> tuple[int, int, int]:
        tier_rank = {
            "cuda": 4,
            "discrete_amd": 3,
            "discrete_intel": 3,
            "integrated": 1,
        }.get(str(g.get("acceleration_tier") or ""), 0)
        ded = int(g.get("dedicated_vram_bytes") or 0)
        shr = int(g.get("shared_memory_bytes") or 0)
        return (tier_rank, ded, shr)

    return max(compatible, key=score)


def analyze_compatibility(
    snapshot: dict[str, Any],
    *,
    selection_mode: str = "auto",
    preferred_gpu_id: str | None = None,
) -> dict[str, Any]:
    """Classify local AI inference readiness conservatively.

    Accounts for OS/display reserve, quantization weights, context window KV cache,
    and runtime overhead — never claims every model will run based on raw VRAM alone.
    """
    mem = snapshot.get("memory") or {}
    total_ram_b = int(mem.get("total_bytes") or 0)
    avail_ram_b = int(mem.get("available_bytes") or 0)
    gpus = list(snapshot.get("gpus") or [])

    selected_gpu: dict[str, Any] | None = None
    if selection_mode == "cpu_only":
        selected_gpu = None
    elif selection_mode == "manual" and preferred_gpu_id:
        selected_gpu = next((g for g in gpus if g.get("id") == preferred_gpu_id), None)
    else:
        selected_gpu = select_best_gpu(gpus)

    # Compute usable memory conservatively:
    # - Reserve ~1.0 GiB on discrete GPUs for OS/display/CUDA context + KV cache.
    # - Reserve ~4.0 GiB of system RAM for Windows OS + IDE + runtime overhead.
    ram_usable_b = max(0, total_ram_b - int(4.0 * GIB))
    gpu_accel_available = False
    cpu_offload_likely = True
    usable_gpu_mem_b = 0

    if selected_gpu is not None and selected_gpu.get("compatible"):
        is_integrated = bool(selected_gpu.get("is_integrated"))
        tier = str(selected_gpu.get("acceleration_tier") or "")
        ded_b = int(selected_gpu.get("dedicated_vram_bytes") or 0)
        shr_b = int(selected_gpu.get("shared_memory_bytes") or 0)

        if not is_integrated and ded_b >= 2 * GIB:
            gpu_accel_available = True
            # Leave headroom for display, CUDA/Vulkan runtime, and 4K-8K KV cache
            overhead_b = max(int(0.8 * GIB), int(ded_b * 0.15))
            usable_gpu_mem_b = max(0, ded_b - overhead_b)
            cpu_offload_likely = usable_gpu_mem_b < int(6.0 * GIB)
        elif is_integrated:
            gpu_accel_available = tier == "integrated"
            # Integrated GPUs draw from the SAME system RAM pool — cap safely below shared limit
            usable_gpu_mem_b = min(shr_b, int(ram_usable_b * 0.5)) if shr_b > 0 else 0
            cpu_offload_likely = True

    effective_budget_b = usable_gpu_mem_b if (gpu_accel_available and not (selected_gpu or {}).get("is_integrated")) else ram_usable_b
    effective_gb = round(effective_budget_b / GIB, 2)
    usable_gpu_gb = round(usable_gpu_mem_b / GIB, 2)

    # Conservative Q4_K_M model size recommendations (weights + ~4K context KV cache + runtime buffer)
    if selection_mode == "cpu_only" or selected_gpu is None or bool(selected_gpu.get("is_integrated")):
        if ram_usable_b >= 24 * GIB:
            recommended = "7B–14B (Q4_K_M, CPU / partial offload)"
            rating = "Moderate (CPU-bound)"
        elif ram_usable_b >= 10 * GIB:
            recommended = "1.5B–3B (Q4_K_M recommended; 7B possible with slow CPU speed)"
            rating = "Limited (CPU-bound / shared memory)"
        elif ram_usable_b >= 4 * GIB:
            recommended = "1.5B (Q4_K_M, short context 2K–4K)"
            rating = "Minimal (CPU-only, small models)"
        else:
            recommended = "Not recommended (<4 GB usable RAM)"
            rating = "Insufficient"
    else:
        if usable_gpu_mem_b >= 20 * GIB:
            recommended = "14B–32B (Q4_K_M)"
            rating = "Excellent"
        elif usable_gpu_mem_b >= 10 * GIB:
            recommended = "7B–14B (Q4_K_M)"
            rating = "Very Good"
        elif usable_gpu_mem_b >= 6.0 * GIB:
            recommended = "7B (Q4_K_M, 4K–8K context)"
            rating = "Good"
        elif usable_gpu_mem_b >= 3.2 * GIB:
            recommended = "3B–7B (Q4_K_M; larger models require CPU offload)"
            rating = "Moderate"
        else:
            recommended = "1.5B–3B (Q4_K_M; CPU offload likely)"
            rating = "Limited"

    suitable = ram_usable_b >= 4 * GIB or usable_gpu_mem_b >= 3.2 * GIB

    notes: list[str] = [
        "Estimates reserve memory for OS/display, inference runtime overhead, and KV cache for a 4K–8K token context window.",
        "Actual fit varies by quantization format, context length, batch size, and concurrent desktop applications — raw VRAM capacity alone does not guarantee every model will run.",
    ]
    if avail_ram_b and avail_ram_b < 4 * GIB:
        notes.append(
            f"Only {avail_ram_b / GIB:.2f} GB RAM is currently free right now; close heavy applications before loading larger models."
        )
    if selected_gpu and selected_gpu.get("is_integrated"):
        notes.append(
            f"'{selected_gpu['name']}' is an integrated GPU sharing system RAM. Expect slower token generation compared to a discrete GPU and keep context lengths modest."
        )
    if selection_mode == "cpu_only":
        notes.append("CPU-only mode is selected: GPU acceleration is disabled by user preference.")

    return {
        "suitable_for_local_ai": suitable,
        "rating": rating,
        "recommended_model_size": recommended,
        "estimated_usable_gpu_memory_bytes": usable_gpu_mem_b,
        "estimated_usable_gpu_memory_gb": usable_gpu_gb,
        "estimated_usable_ram_bytes": ram_usable_b,
        "estimated_usable_ram_gb": round(ram_usable_b / GIB, 2),
        "effective_budget_gb": effective_gb,
        "gpu_acceleration_available": gpu_accel_available,
        "cpu_offloading_required": cpu_offload_likely,
        "selected_gpu_id": selected_gpu["id"] if selected_gpu else None,
        "selected_gpu_name": selected_gpu["name"] if selected_gpu else "CPU Only",
        "selection_mode": selection_mode,
        "notes": notes,
    }


class HardwareDetector:
    """Runs full or lightweight live hardware scans."""

    def scan_full(self) -> dict[str, Any]:
        system = detect_system()
        memory = detect_memory()
        cpu = detect_cpu(include_live_usage=True)
        gpu_res = detect_gpus(total_ram_bytes=memory.get("total_bytes"))
        storage = detect_storage()
        scanned_at = _now_iso()

        errors = [
            *cpu.get("errors", []),
            *memory.get("errors", []),
            *gpu_res.get("errors", []),
            *storage.get("errors", []),
        ]

        return {
            "scanned_at": scanned_at,
            "system": system,
            "cpu": cpu,
            "memory": memory,
            "gpus": gpu_res["gpus"],
            "gpu_count": gpu_res["count"],
            "gpu_diagnostics": gpu_res["diagnostics"],
            "storage": storage,
            "errors": errors,
        }

    def scan_live(self, last_snapshot: dict[str, Any] | None = None) -> dict[str, Any]:
        """Lightweight live CPU/RAM refresh for real-time UI updates."""
        cpu = detect_cpu(include_live_usage=True)
        memory = detect_memory()
        return {
            "timestamp": _now_iso(),
            "cpu_utilisation_percent": cpu.get("utilisation_percent"),
            "memory": memory,
            "gpu_count": len((last_snapshot or {}).get("gpus") or []),
        }
