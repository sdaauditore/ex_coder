"""Real command execution, streaming, isolation, and lifecycle tests for the terminal."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.tools.terminal import TerminalProcessManager, detect_shells


def _make_app(tmp_path: Path):
    settings = Settings(
        app_name="Offline AI IDE",
        app_version="0.1.0",
        offline_mode=True,
        host="127.0.0.1",
        port=8000,
        log_level="WARNING",
        db_path=tmp_path / "term_test.db",
        ollama_base_url="http://127.0.0.1:11434",
        default_provider="ollama",
        cors_origins=["http://127.0.0.1:5173"],
    )
    return create_app(settings)


def _build_local_wheel(dest_dir: Path, pkg_name: str = "demo_offline_pkg", version: str = "0.1.0") -> Path:
    """Build a valid pure-Python .whl file using stdlib only (works fully offline)."""
    whl_path = dest_dir / f"{pkg_name}-{version}-py3-none-any.whl"
    dist_info = f"{pkg_name}-{version}.dist-info"
    code = f"def ping() -> str:\n    return 'pong-{version}'\n"
    metadata = f"Metadata-Version: 2.1\nName: {pkg_name}\nVersion: {version}\n"
    wheel_txt = "Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: true\nTag: py3-none-any\n"

    files = {
        f"{pkg_name}/__init__.py": code.encode("utf-8"),
        f"{dist_info}/METADATA": metadata.encode("utf-8"),
        f"{dist_info}/WHEEL": wheel_txt.encode("utf-8"),
    }
    record_lines: list[str] = []
    with zipfile.ZipFile(whl_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for arcname, content in files.items():
            zf.writestr(arcname, content)
            digest = base64.urlsafe_b64encode(hashlib.sha256(content).digest()).rstrip(b"=").decode()
            record_lines.append(f"{arcname},sha256={digest},{len(content)}")
        record_lines.append(f"{dist_info}/RECORD,,")
        zf.writestr(f"{dist_info}/RECORD", "\n".join(record_lines) + "\n")
    return whl_path


def test_shell_detection_and_workspace_permissions(tmp_path: Path) -> None:
    shells = {s.id: s for s in detect_shells()}
    assert "powershell" in shells and "cmd" in shells and "bash" in shells

    ws = tmp_path / "term_ws"
    ws.mkdir()
    app = _make_app(tmp_path)
    with TestClient(app) as client:
        client.post("/api/fs/workspace/open", json={"path": str(ws)})
        resp = client.get("/api/terminal/shells")
        assert resp.status_code == 200
        assert len(resp.json()["shells"]) == 3

        # Reject escaping workspace subdir
        bad = client.post("/api/terminal/sessions", json={"subdir": "../escape"})
        assert bad.status_code == 403

        # Create valid session and verify health reports ready
        created = client.post("/api/terminal/sessions", json={"title": "Main PS"})
        assert created.status_code == 200
        sid = created.json()["session_id"]
        assert client.get("/api/terminal/sessions").json()["sessions"][0]["title"] == "Main PS"
        assert client.delete(f"/api/terminal/sessions/{sid}").status_code == 200


def test_real_commands_python_dir_cd_exit_code_and_package_install(tmp_path: Path) -> None:
    ws = tmp_path / "proj"
    ws.mkdir()
    sub = ws / "sub"
    sub.mkdir()
    (sub / "hello.txt").write_text("hi\n", encoding="utf-8")

    # Build a local pure-Python wheel to test real pip package installation offline.
    whl = _build_local_wheel(ws)
    target_lib = ws / "vendor_lib"
    target_lib.mkdir()

    shells = {s.id: s for s in detect_shells()}
    manager = TerminalProcessManager()

    async def scenario() -> None:
        try:
            # 1. PowerShell: Python exec, dir listing, stderr, non-zero exit, cd inside & blocked outside
            if shells["powershell"].available:
                ps = manager.create_session(ws, shell="powershell", title="PS Test")
                res = await ps.execute('python -c "import sys; print(\'PS_OK\'); sys.stderr.write(\'PS_ERR\\n\')"')
                assert res["exit_code"] == 0
                joined_out = "".join(e["data"] for e in ps.history if e["type"] == "stdout")
                joined_err = "".join(e["data"] for e in ps.history if e["type"] == "stderr")
                assert "PS_OK" in joined_out
                assert "PS_ERR" in joined_err

                # Directory listing
                res_dir = await ps.execute("Get-ChildItem -Name")
                assert res_dir["exit_code"] == 0
                assert "sub" in "".join(e["data"] for e in ps.history if e["type"] == "stdout")

                # Working directory change preserved across commands
                res_cd = await ps.execute("Set-Location sub")
                assert res_cd["exit_code"] == 0
                assert Path(res_cd["cwd"]).resolve() == sub.resolve()

                # Attempt to escape workspace root must be blocked
                res_escape = await ps.execute("Set-Location ../..")
                assert Path(res_escape["cwd"]).resolve() == sub.resolve()
                assert "workspace guard" in "".join(e["data"] for e in ps.history if e["type"] == "stderr").lower()

                # Return to root & test real pip package installation into test project
                await ps.execute("Set-Location ..")
                res_pip = await ps.execute(
                    f'python -m pip install --no-index --no-deps --target "{target_lib}" "{whl}"'
                )
                assert res_pip["exit_code"] == 0
                res_imp = await ps.execute(
                    f'python -c "import sys; sys.path.insert(0, r\'{target_lib}\'); import demo_offline_pkg; print(demo_offline_pkg.ping())"'
                )
                assert res_imp["exit_code"] == 0
                assert "pong-0.1.0" in "".join(e["data"] for e in ps.history if e["type"] == "stdout")

                # Non-zero exit code
                res_fail = await ps.execute('python -c "import sys; sys.exit(7)"')
                assert res_fail["exit_code"] == 7

            # 2. Windows CMD
            if shells["cmd"].available:
                cmd_s = manager.create_session(ws, shell="cmd", title="CMD Test")
                res = await cmd_s.execute("dir /b")
                assert res["exit_code"] == 0
                assert "sub" in "".join(e["data"] for e in cmd_s.history if e["type"] == "stdout")
                res_cd = await cmd_s.execute("cd sub")
                assert res_cd["exit_code"] == 0
                assert Path(res_cd["cwd"]).resolve() == sub.resolve()

            # 3. Bash (Git Bash on Windows or /bin/bash on Linux)
            if shells["bash"].available:
                sh_s = manager.create_session(ws, shell="bash", title="Bash Test")
                res = await sh_s.execute("ls")
                assert res["exit_code"] == 0
                assert "sub" in "".join(e["data"] for e in sh_s.history if e["type"] == "stdout")
                res_cd = await sh_s.execute("cd sub")
                assert res_cd["exit_code"] == 0
                assert Path(res_cd["cwd"]).resolve() == sub.resolve()
        finally:
            await manager.shutdown_all()

    asyncio.run(scenario())


def test_timeout_and_process_termination(tmp_path: Path) -> None:
    ws = tmp_path / "proc_ws"
    ws.mkdir()
    manager = TerminalProcessManager()

    async def scenario() -> None:
        try:
            # Timeout test (enforces min 5s clamped timeout in execute)
            sess = manager.create_session(ws, shell="powershell", timeout_seconds=5.0)
            res = await sess.execute('python -c "import time; time.sleep(30)"', timeout_seconds=5.0)
            assert res["status"] == "timed_out"
            assert res["exit_code"] == -1

            # Manual termination test
            sess2 = manager.create_session(ws, shell="powershell", timeout_seconds=60.0)
            run_task = asyncio.create_task(
                sess2.execute('python -c "import time; print(\'STARTED\', flush=True); time.sleep(30)"')
            )
            await asyncio.sleep(1.0)
            killed = await sess2.terminate()
            assert killed is True
            res2 = await run_task
            assert res2["status"] == "terminated"
        finally:
            await manager.shutdown_all()

    asyncio.run(scenario())


def test_websocket_streaming_end_to_end(tmp_path: Path) -> None:
    ws = tmp_path / "ws_proj"
    ws.mkdir()
    app = _make_app(tmp_path)

    with TestClient(app) as client:
        client.post("/api/fs/workspace/open", json={"path": str(ws)})
        sess = client.post("/api/terminal/sessions", json={"shell": "powershell"}).json()
        sid = sess["session_id"]

        with client.websocket_connect(f"/api/terminal/ws/{sid}") as socket:
            first = socket.receive_json()
            assert first["type"] == "session"
            socket.send_json({"type": "exec", "command": 'python -c "print(\'WS_STREAM_OK\')"'})

            seen_stdout = ""
            end_event = None
            for _ in range(30):
                ev = socket.receive_json()
                if ev["type"] == "stdout":
                    seen_stdout += ev["data"]
                elif ev["type"] == "command_end":
                    end_event = ev
                    break

            assert "WS_STREAM_OK" in seen_stdout
            assert end_event is not None
            assert end_event["exit_code"] == 0
