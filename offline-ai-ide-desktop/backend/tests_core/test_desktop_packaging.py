"""Automated tests for standalone desktop backend lifecycle, packaging configs, and icons."""

from __future__ import annotations

import json
import socket
import struct
import subprocess
import sys
import time
from pathlib import Path

import httpx

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
TAURI_DIR = REPO_ROOT / "src-tauri"
RUN_SERVER = REPO_ROOT / "backend" / "run_server.py"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_tauri_configs_and_no_bundled_llm_weights() -> None:
    base_cfg = json.loads((TAURI_DIR / "tauri.conf.json").read_text(encoding="utf-8"))
    win_cfg = json.loads((TAURI_DIR / "tauri.windows.conf.json").read_text(encoding="utf-8"))
    lin_cfg = json.loads((TAURI_DIR / "tauri.linux.conf.json").read_text(encoding="utf-8"))

    assert base_cfg["productName"] == "Offline AI IDE"
    assert base_cfg["identifier"] == "com.local.offline-ai-ide"
    assert "ws://127.0.0.1:8000" in base_cfg["app"]["security"]["csp"]
    assert "binaries/offline-ai-ide-backend" in base_cfg["bundle"]["externalBin"]
    assert base_cfg["bundle"]["windows"]["nsis"]["createDesktopShortcut"] is True
    assert set(win_cfg["bundle"]["targets"]) == {"msi", "nsis"}
    assert set(lin_cfg["bundle"]["targets"]) == {"appimage", "deb", "rpm"}

    # Ensure no large LLM weights are accidentally placed inside src-tauri
    forbidden_exts = {".gguf", ".safetensors", ".ckpt", ".pt", ".pth", ".onnx"}
    for p in TAURI_DIR.rglob("*"):
        if p.is_file():
            assert p.suffix.lower() not in forbidden_exts, f"Unexpected model weight file: {p}"


def test_generated_icons_are_valid_multi_resolution() -> None:
    icons = TAURI_DIR / "icons"
    expected_pngs = {
        "32x32.png": (32, 32),
        "128x128.png": (128, 128),
        "128x128@2x.png": (256, 256),
        "icon.png": (512, 512),
    }
    for name, (ew, eh) in expected_pngs.items():
        data = (icons / name).read_bytes()
        assert data[:8] == b"\x89PNG\r\n\x1a\n"
        w, h = struct.unpack(">II", data[16:24])
        assert (w, h) == (ew, eh), f"{name} expected {(ew, eh)}, got {(w, h)}"

    ico = (icons / "icon.ico").read_bytes()
    reserved, ico_type, count = struct.unpack("<HHH", ico[:6])
    assert (reserved, ico_type) == (0, 1)
    assert count == 6


def test_run_server_refuses_non_loopback_host(tmp_path: Path) -> None:
    proc = subprocess.run(
        [sys.executable, str(RUN_SERVER), "--host", "0.0.0.0", "--port", "9999", "--data-dir", str(tmp_path)],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert proc.returncode == 2
    assert "loopback" in proc.stderr.lower()


def test_standalone_backend_lifecycle_startup_status_and_graceful_shutdown(tmp_path: Path) -> None:
    port = _free_port()
    data_dir = tmp_path / "desktop_userdata"
    proc = subprocess.Popen(
        [
            sys.executable,
            str(RUN_SERVER),
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--data-dir",
            str(data_dir),
            "--log-level",
            "WARNING",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    base_url = f"http://127.0.0.1:{port}"
    try:
        # Poll fast /api/health/live just like the Tauri Rust shell does
        healthy = False
        deadline = time.time() + 15.0
        while time.time() < deadline:
            try:
                r = httpx.get(f"{base_url}/api/health/live", timeout=1.5)
                if r.status_code == 200 and r.json().get("status") == "ok":
                    healthy = True
                    break
            except Exception:
                time.sleep(0.2)
        assert healthy, f"Standalone backend did not become healthy on {base_url}"

        # Also verify full /api/health reports all modules ready
        full = httpx.get(f"{base_url}/api/health", timeout=8.0)
        assert full.status_code == 200
        assert full.json()["modules"]["security"] == "ready"

        # Verify /api/system/status reflects isolated OS data dir & live PID
        st = httpx.get(f"{base_url}/api/system/status", timeout=8.0)
        assert st.status_code == 200
        body = st.json()
        assert isinstance(body["pid"], int) and body["pid"] > 0
        assert Path(body["data_dir"]).resolve() == data_dir.resolve()
        assert (data_dir / "offline_ai_ide.db").is_file()
        assert body["offline_mode"] is True
        assert body["managed_shutdown_available"] is True

        # Trigger graceful shutdown just like Tauri RunEvent::ExitRequested
        sd = httpx.post(f"{base_url}/api/system/shutdown", timeout=5.0)
        assert sd.status_code == 200
        assert sd.json()["status"] == "shutting_down"

        rc = proc.wait(timeout=8.0)
        assert rc == 0, f"Expected graceful exit code 0, got {rc}"
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5)
