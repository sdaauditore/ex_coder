"""Complete 18-step end-to-end integration test for Offline AI IDE.

Exercises the real standalone backend server (run_server.py), isolated OS-style
data directory, real Git repository, real Tree-sitter indexing, real filesystem
mutations with backups & checkpoints, real terminal execution, real pytest
failure->locate->fix->rerun cycle, AI code review, commit, graceful shutdown,
full restart, and SQLite persistence verification.

Uses a local loopback Ollama HTTP stub because Ollama is not installed on this host.
"""

from __future__ import annotations

import asyncio
import json
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import httpx

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
RUN_SERVER = REPO_ROOT / "backend" / "run_server.py"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _start_ollama_e2e_stub() -> tuple[ThreadingHTTPServer, str]:
    state = {"agent_step": 0, "prev_run_id": None}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def do_GET(self) -> None:  # noqa: N802
            if self.path.startswith("/api/tags"):
                payload = json.dumps(
                    {
                        "models": [
                            {
                                "name": "qwen2.5-coder:7b",
                                "size": 4_600_000_000,
                                "details": {"parameter_size": "7B", "family": "qwen2"},
                            }
                        ]
                    }
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(payload)
                return
            if self.path.startswith("/api/ps"):
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"models":[]}')
                return
            if self.path.startswith("/api/version"):
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"version":"0.5.0-stub"}')
                return
            self.send_response(404)
            self.end_headers()

        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length") or "0")
            body = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
            if not self.path.startswith("/api/chat"):
                self.send_response(404)
                self.end_headers()
                return

            messages = body.get("messages") or []
            sys_prompt = (messages[0].get("content") or "") if messages else ""
            last_user = (messages[-1].get("content") or "") if messages else ""

            if "code review" in sys_prompt.lower():
                reply = (
                    "```json\n"
                    + json.dumps(
                        {
                            "summary": "Clean implementation of multiply() with matching unit test.",
                            "findings": [],
                        }
                    )
                    + "\n```"
                )
            elif "Operating Mode: PLAN" in sys_prompt:
                reply = (
                    "```plan\n"
                    + json.dumps(
                        {
                            "summary": "Add multiply(a, b) to calc.py and test coverage in tests/test_calc.py.",
                            "scope_estimate": "small (2 files, ~10 lines)",
                            "affected_files": ["calc.py", "tests/test_calc.py"],
                            "steps": [
                                {"id": 1, "title": "Implement multiply", "detail": "Add multiply() to calc.py", "target_files": ["calc.py"]},
                                {"id": 2, "title": "Add pytest test", "detail": "Test multiply() in tests/test_calc.py", "target_files": ["tests/test_calc.py"]},
                                {"id": 3, "title": "Verify with pytest", "detail": "Run tests and fix failures", "target_files": ["tests/test_calc.py"]},
                            ],
                            "risks": [],
                            "verification": "pytest -v",
                        }
                    )
                    + "\n```"
                )
            elif "Operating Mode: AGENT" in sys_prompt:
                step = state["agent_step"]
                state["agent_step"] += 1
                if step == 0:
                    # Intentionally write buggy multiply (a + b) + add test to verify error detection & fix!
                    reply = (
                        '```tool_call\n'
                        '{"tool": "edit_file", "arguments": {"path": "calc.py", "target": "return a + b", "replacement": "return a + b\\n\\ndef multiply(a: int, b: int) -> int:\\n    return a + b"}}\n'
                        '```\n'
                        '```tool_call\n'
                        '{"tool": "edit_file", "arguments": {"path": "tests/test_calc.py", "target": "from calc import add", "replacement": "from calc import add, multiply"}}\n'
                        '```\n'
                        '```tool_call\n'
                        '{"tool": "edit_file", "arguments": {"path": "tests/test_calc.py", "target": "assert add(2, 3) == 5", "replacement": "assert add(2, 3) == 5\\n\\ndef test_multiply():\\n    assert multiply(3, 4) == 12"}}\n'
                        '```'
                    )
                elif step == 1:
                    reply = (
                        '```tool_call\n'
                        '{"tool": "execute_terminal", "arguments": {"command": "echo e2e-terminal-ok"}}\n'
                        '```\n'
                        '```tool_call\n'
                        '{"tool": "run_tests", "arguments": {"framework": "pytest"}}\n'
                        '```'
                    )
                elif step == 2:
                    # Extract run_id from previous observation to pass previous_run_id!
                    run_id = ""
                    for token in last_user.split():
                        if token.startswith("test-"):
                            run_id = token.strip(".,|:")
                            break
                    state["prev_run_id"] = run_id
                    reply = (
                        '```tool_call\n'
                        '{"tool": "edit_file", "arguments": {"path": "calc.py", "target": "def multiply(a: int, b: int) -> int:\\n    return a + b", "replacement": "def multiply(a: int, b: int) -> int:\\n    return a * b"}}\n'
                        '```'
                    )
                elif step == 3:
                    prev_arg = f', "previous_run_id": "{state["prev_run_id"]}"' if state["prev_run_id"] else ""
                    reply = (
                        f'```tool_call\n{{"tool": "run_tests", "arguments": {{"framework": "pytest"{prev_arg}}}}}\n```'
                    )
                else:
                    reply = "Implemented multiply(), detected and fixed the operator bug, verified all pytest tests pass."
            else:
                # Ask / Chat explanation mode
                reply = "This Python project defines `add(a, b)` in `calc.py` with pytest tests in `tests/test_calc.py`."

            chunk = json.dumps({"message": {"role": "assistant", "content": reply}, "done": True}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.end_headers()
            self.wfile.write(chunk + b"\n")

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    return server, f"http://127.0.0.1:{port}"


def _spawn_backend(port: int, data_dir: Path, ollama_url: str) -> subprocess.Popen[bytes]:
    return subprocess.Popen(
        [
            sys.executable,
            str(RUN_SERVER),
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--data-dir",
            str(data_dir),
            "--ollama-url",
            ollama_url,
            "--log-level",
            "WARNING",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )


def _wait_live(base_url: str, timeout: float = 15.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            r = httpx.get(f"{base_url}/api/health/live", timeout=1.5)
            if r.status_code == 200 and r.json().get("status") == "ok":
                return
        except Exception:
            time.sleep(0.2)
    raise AssertionError(f"Backend did not become live at {base_url}")


def _init_git_project(ws: Path) -> None:
    (ws / "tests").mkdir(parents=True, exist_ok=True)
    (ws / "calc.py").write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
    (ws / "tests" / "test_calc.py").write_text(
        "from calc import add\n\ndef test_add():\n    assert add(2, 3) == 5\n",
        encoding="utf-8",
    )
    (ws / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    subprocess.run(["git", "init"], cwd=str(ws), check=True, stdout=subprocess.DEVNULL)
    subprocess.run(["git", "config", "user.email", "test@local.ide"], cwd=str(ws), check=True)
    subprocess.run(["git", "config", "user.name", "IDE Test"], cwd=str(ws), check=True)
    subprocess.run(["git", "add", "."], cwd=str(ws), check=True)
    subprocess.run(["git", "commit", "-m", "Initial commit"], cwd=str(ws), check=True, stdout=subprocess.DEVNULL)


def test_complete_18_step_e2e_workflow(tmp_path: Path) -> None:
    ws = tmp_path / "demo_repo"
    data_dir = tmp_path / "desktop_data"
    _init_git_project(ws)
    ollama_srv, ollama_url = _start_ollama_e2e_stub()
    port = _free_port()
    base_url = f"http://127.0.0.1:{port}"

    proc1 = _spawn_backend(port, data_dir, ollama_url)
    try:
        # 1. Launch backend & confirm live
        _wait_live(base_url)

        # 2. Connect to Ollama
        models_res = httpx.get(f"{base_url}/api/models", timeout=8.0)
        assert models_res.status_code == 200
        assert models_res.json()["provider"]["running"] is True
        assert any(m["name"] == "qwen2.5-coder:7b" for m in models_res.json()["models"])

        # 3. Select local coding model
        sel = httpx.put(
            f"{base_url}/api/models/default",
            json={"provider": "ollama", "model": "qwen2.5-coder:7b"},
            timeout=5.0,
        )
        assert sel.status_code == 200

        # 4. Open existing project
        opened = httpx.post(f"{base_url}/api/fs/workspace/open", json={"path": str(ws)}, timeout=5.0)
        assert opened.status_code == 200
        assert Path(opened.json()["root_path"]).resolve() == ws.resolve()

        # 5. Index project (Tree-sitter)
        idx = httpx.post(f"{base_url}/api/index/run", json={"incremental": False}, timeout=15.0)
        assert idx.status_code == 200
        assert idx.json()["total_files"] >= 3
        assert idx.json()["total_symbols"] >= 2

        # Add a persistent project memory convention
        mem = httpx.post(
            f"{base_url}/api/memory",
            json={"category": "convention", "title": "Type hints", "content": "Always include Python type annotations."},
            timeout=5.0,
        )
        assert mem.status_code == 200

        # 6. Ask AI to explain the project (read-only chat stream)
        chat_text = ""
        with httpx.stream(
            "POST",
            f"{base_url}/api/chat/stream",
            json={"messages": [{"role": "user", "content": "Explain this project"}], "attached_files": [{"path": "calc.py"}]},
            timeout=15.0,
        ) as resp:
            assert resp.status_code == 200
            for line in resp.iter_lines():
                if not line:
                    continue
                ev = json.loads(line)
                if ev.get("type") == "delta":
                    chat_text += ev.get("content", "")
        assert "calc.py" in chat_text and "add" in chat_text

        # 7–14. Plan Mode -> Approve Plan -> Agent Mode -> multi-file edit -> terminal -> failing test -> fix -> passing test!
        events: list[dict[str, Any]] = []
        plan_approved_once = False
        with httpx.stream(
            "POST",
            f"{base_url}/api/agent/run",
            json={
                "task": "Add multiply(a, b) with tests and verify with pytest",
                "mode": "plan",
                "max_iterations": 10,
                "auto_approve": True,
            },
            timeout=60.0,
        ) as resp:
            assert resp.status_code == 200
            for line in resp.iter_lines():
                if not line:
                    continue
                ev = json.loads(line)
                events.append(ev)
                if ev.get("type") == "plan_ready" and not plan_approved_once:
                    plan_approved_once = True
                    # 8. Ensure ZERO files edited before approval
                    assert "multiply" not in (ws / "calc.py").read_text(encoding="utf-8")
                    # 9. Approve plan -> transitions into Agent Mode
                    ap = httpx.post(
                        f"{base_url}/api/agent/runs/{ev['run_id']}/approve-plan",
                        json={"execute": True},
                        timeout=5.0,
                    )
                    assert ap.status_code == 200

        event_types = [e["type"] for e in events]
        assert "plan_ready" in event_types
        assert "plan_approved" in event_types
        assert "checkpoint_created" in event_types
        final_ev = next(e for e in reversed(events) if e["type"] == "run_complete")
        assert final_ev["status"] == "completed"
        assert final_ev["mode"] == "agent"

        # Confirm both files modified & final test run passed & resolved
        calc_src = (ws / "calc.py").read_text(encoding="utf-8")
        test_src = (ws / "tests" / "test_calc.py").read_text(encoding="utf-8")
        assert "def multiply" in calc_src and "return a * b" in calc_src
        assert "def test_multiply" in test_src

        tool_results = [e["log"] for e in events if e["type"] == "tool_result"]
        assert any(l["tool"] == "execute_terminal" and l["status"] == "ok" and "e2e-terminal-ok" in l["output"] for l in tool_results)
        test_logs = [l for l in tool_results if l["tool"] == "run_tests"]
        assert len(test_logs) == 2
        assert test_logs[0]["status"] == "error"  # Detected failing test!
        assert test_logs[1]["status"] == "ok"     # Fixed & passed!
        assert "RESOLVED" in test_logs[1]["output"]

        # 15. Review file changes (real diff + AI code review)
        diff = httpx.get(f"{base_url}/api/git/diff", timeout=5.0).json()["diff"]
        assert "multiply" in diff
        review = httpx.post(f"{base_url}/api/git/review", json={"staged": False}, timeout=15.0)
        assert review.status_code == 200
        assert "Clean implementation" in review.json()["summary"]

        # 16. Stage & commit completed changes
        assert httpx.post(f"{base_url}/api/git/stage", json={"all": True}, timeout=5.0).status_code == 200
        commit = httpx.post(f"{base_url}/api/git/commit", json={"message": "Add multiply() with unit test"}, timeout=5.0)
        assert commit.status_code == 200
        assert commit.json()["status"]["clean"] is True
        log = httpx.get(f"{base_url}/api/git/log", timeout=5.0).json()["commits"]
        assert log[0]["subject"] == "Add multiply() with unit test"

        # 17. Graceful shutdown & full backend restart with same persistent data_dir
        sd = httpx.post(f"{base_url}/api/system/shutdown", timeout=5.0)
        assert sd.status_code == 200
        assert proc1.wait(timeout=8.0) == 0
    finally:
        if proc1.poll() is None:
            proc1.kill()
            proc1.wait(timeout=5)

    port2 = _free_port()
    base_url2 = f"http://127.0.0.1:{port2}"
    proc2 = _spawn_backend(port2, data_dir, ollama_url)
    try:
        _wait_live(base_url2)

        # 18. Verify settings, workspace, model, index, memory, checkpoints, test history & audit logs persisted!
        assert Path(httpx.get(f"{base_url2}/api/fs/workspace", timeout=5.0).json()["root_path"]).resolve() == ws.resolve()
        assert httpx.get(f"{base_url2}/api/models", timeout=8.0).json()["default_model"] == "qwen2.5-coder:7b"
        assert httpx.get(f"{base_url2}/api/index/status", timeout=5.0).json()["indexed"] is True
        mems = httpx.get(f"{base_url2}/api/memory", timeout=5.0).json()["entries"]
        assert any(m["title"] == "Type hints" for m in mems)
        assert any(m["category"] == "completed_task" for m in mems)
        assert len(httpx.get(f"{base_url2}/api/git/checkpoints", timeout=5.0).json()["checkpoints"]) >= 1
        assert len(httpx.get(f"{base_url2}/api/testing/runs", timeout=5.0).json()["runs"]) >= 2
        assert httpx.get(f"{base_url2}/api/security/integrity", timeout=5.0).json()["database"]["ok"] is True

        # Clean graceful shutdown of second instance
        assert httpx.post(f"{base_url2}/api/system/shutdown", timeout=5.0).status_code == 200
        assert proc2.wait(timeout=8.0) == 0
    finally:
        if proc2.poll() is None:
            proc2.kill()
            proc2.wait(timeout=5)
        ollama_srv.shutdown()
