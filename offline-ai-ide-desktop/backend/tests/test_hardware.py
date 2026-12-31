"""Real host tests for Step 2 hardware detection, GPU selection, and SQLite persistence."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from hardware import analyze_compatibility, detect_cpu, detect_gpus, detect_memory, detect_storage, detect_system
from main import create_app


def test_real_host_cpu_ram_storage_os_gpu_detection() -> None:
    cpu = detect_cpu(include_live_usage=True)
    assert cpu["model"] and cpu["model"] != "Unknown CPU"
    assert cpu["physical_cores"] and cpu["physical_cores"] >= 1
    assert cpu["logical_processors"] and cpu["logical_processors"] >= cpu["physical_cores"]
    assert cpu["utilisation_percent"] is not None

    mem = detect_memory()
    assert mem["total_bytes"] and mem["total_bytes"] > 1024**3
    assert mem["available_bytes"] is not None and mem["available_bytes"] >= 0
    assert mem["used_bytes"] is not None

    storage = detect_storage()
    assert len(storage["drives"]) >= 1
    assert storage["drives"][0]["total_bytes"] > 0

    sys_info = detect_system()
    assert sys_info["caption"]
    assert sys_info["architecture"]

    gpu_res = detect_gpus(total_ram_bytes=mem["total_bytes"])
    assert "diagnostics" in gpu_res
    assert "nvidia_smi_available" in gpu_res["diagnostics"]
    assert "nvml_available" in gpu_res["diagnostics"]


def test_multi_gpu_compatibility_and_cpu_only_logic() -> None:
    snapshot = {
        "memory": {"total_bytes": 32 * 1024**3, "available_bytes": 24 * 1024**3},
        "gpus": [
            {
                "id": "gpu-0",
                "vendor": "Intel",
                "name": "Intel(R) UHD Graphics 730",
                "is_integrated": True,
                "dedicated_vram_bytes": 0,
                "shared_memory_bytes": 16 * 1024**3,
                "compatible": True,
                "acceleration_tier": "integrated",
            },
            {
                "id": "gpu-1",
                "vendor": "NVIDIA",
                "name": "NVIDIA GeForce RTX 4070",
                "is_integrated": False,
                "dedicated_vram_bytes": 12 * 1024**3,
                "shared_memory_bytes": 16 * 1024**3,
                "compatible": True,
                "acceleration_tier": "cuda",
            },
        ],
    }

    auto = analyze_compatibility(snapshot, selection_mode="auto")
    assert auto["selected_gpu_id"] == "gpu-1"
    assert auto["gpu_acceleration_available"] is True
    assert auto["estimated_usable_gpu_memory_gb"] < 12.0  # Overhead + KV cache reserved!

    manual = analyze_compatibility(snapshot, selection_mode="manual", preferred_gpu_id="gpu-0")
    assert manual["selected_gpu_id"] == "gpu-0"
    assert manual["cpu_offloading_required"] is True

    cpu_only = analyze_compatibility(snapshot, selection_mode="cpu_only")
    assert cpu_only["selected_gpu_id"] is None
    assert cpu_only["gpu_acceleration_available"] is False
    assert cpu_only["cpu_offloading_required"] is True


def test_api_scan_selection_and_sqlite_persistence(tmp_path: Path) -> None:
    db_file = tmp_path / "hw_config.db"
    app1 = create_app(db_path=db_file)
    with TestClient(app1) as c1:
        res = c1.get("/api/hardware")
        assert res.status_code == 200
        data = res.json()
        assert data["snapshot"]["cpu"]["model"]
        assert data["last_scan_time"]

        # Switch to CPU-only and confirm validation for bogus GPU ID
        bad = c1.put("/api/hardware/gpu-selection", json={"mode": "manual", "preferred_gpu_id": "gpu-999"})
        assert bad.status_code == 404

        cpu_sel = c1.put("/api/hardware/gpu-selection", json={"mode": "cpu_only"})
        assert cpu_sel.status_code == 200
        assert cpu_sel.json()["gpu_selection"]["mode"] == "cpu_only"

        # Rescan works
        resc = c1.post("/api/hardware/scan")
        assert resc.status_code == 200
        assert resc.json()["compatibility"]["selection_mode"] == "cpu_only"

        # Live tick works
        live = c1.get("/api/hardware/live")
        assert live.status_code == 200
        assert "memory" in live.json()

    # Restart against same SQLite DB -> selection persists!
    app2 = create_app(db_path=db_file)
    with TestClient(app2) as c2:
        sel = c2.get("/api/hardware/gpu-selection").json()["gpu_selection"]
        assert sel["mode"] == "cpu_only"
