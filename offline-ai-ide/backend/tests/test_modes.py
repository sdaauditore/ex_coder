"""Independent tests for ASK, PLAN, and AGENT modes, pause/resume, and elevated-privilege gates."""

from __future__ import annotations

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from app.agent import AgentRunManager, classify_command_risk, parse_execution_plan
from app.db.database import Database
from app.models.manager import ModelManager
from app.models.ollama import OllamaProvider
from app.tools.filesystem import FilesystemWorkspaceService
from app.tools.terminal import TerminalProcessManager


class _ScriptedOllama:
    def __init__(self, responses: list[str]) -> None:
        self.responses = list(responses)
        self.idx = 0
        self.observations: list[str] = []
        parent = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                return

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
                msgs = payload.get("messages", [])
                if msgs and msgs[-1]["role"] == "user":
                    parent.observations.append(msgs[-1]["content"])

                reply = parent.responses[min(parent.idx, len(parent.responses) - 1)]
                parent.idx += 1

                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson")
                self.end_headers()
                self.wfile.write((json.dumps({"message": {"role": "assistant", "content": reply}, "done": False}) + "\n").encode())
                self.wfile.write((json.dumps({"message": {"role": "assistant", "content": ""}, "done": True}) + "\n").encode())
                self.wfile.flush()

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base_url = f"http://127.0.0.1:{self.server.server_port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self) -> _ScriptedOllama:
        self.thread.start()
        return self

    def __exit__(self, *args: object) -> None:
        self.server.shutdown()
        self.server.server_close()


def _setup_env(tmp_path: Path, base_url: str):
    ws = tmp_path / "modes_ws"
    ws.mkdir()
    (ws / "math_util.py").write_text("def double(x):\n    return x * 2\n", encoding="utf-8")
    (ws / "test_math_util.py").write_text(
        "from math_util import double\ndef test_double():\n    assert double(3) == 6\n",
        encoding="utf-8",
    )
    db = Database(tmp_path / "modes.db")
    db.initialize("0.1.0")
    fs = FilesystemWorkspaceService(db)
    fs.open_workspace(str(ws))
    tm = TerminalProcessManager()
    mm = ModelManager(db)
    mm.register_provider(OllamaProvider(base_url=base_url))
    mm.set_default_model("qwen2.5-coder:1.5b")
    return ws, tm, AgentRunManager(mm, fs, tm)


def test_command_risk_classifier_catches_elevated_and_destructive() -> None:
    for dangerous in (
        "sudo rm -rf /tmp/foo",
        "Start-Process powershell -Verb RunAs",
        "Remove-Item dist -Recurse -Force",
        "git reset --hard HEAD~1",
        "git push --force origin main",
        "winget install Something",
        "chmod 777 /etc/passwd",
    ):
        risk, always_confirm, reason = classify_command_risk(dangerous)
        assert risk == "high", f"Expected high risk for {dangerous}"
        assert always_confirm is True
        assert reason

    risk, always_confirm, reason = classify_command_risk("python -m pytest")
    assert risk == "medium"
    assert always_confirm is False
    assert reason is None


def test_ask_mode_strictly_readonly(tmp_path: Path) -> None:
    replies = [
        # Attempts read_file (allowed) AND create_file (MUST be blocked in ASK mode!)
        '```tool_call\n{"tool":"read_file","arguments":{"path":"math_util.py"}}\n```\n'
        '```tool_call\n{"tool":"create_file","arguments":{"path":"hacked.py","content":"nope"}}\n```',
        "`math_util.py` defines `double(x)` which returns `x * 2`.",
    ]
    with _ScriptedOllama(replies) as stub:
        ws, tm, agent = _setup_env(tmp_path, stub.base_url)

        async def scenario() -> None:
            events: list[dict[str, Any]] = []
            try:
                async for ev in agent.execute_run(
                    task="Explain math_util.py",
                    mode="ask",
                    auto_approve=True,  # Even with auto_approve, ASK must block writes!
                ):
                    events.append(ev)
            finally:
                await tm.shutdown_all()

            assert not (ws / "hacked.py").exists()
            results = [e["log"] for e in events if e["type"] == "tool_result"]
            assert results[0]["tool"] == "read_file" and results[0]["status"] == "ok"
            assert results[1]["tool"] == "create_file" and results[1]["status"] == "denied"
            assert "disabled in ASK mode" in (results[1]["error"] or "")

            final_tel = [e["telemetry"] for e in events if e["type"] == "telemetry_update"][-1]
            assert "math_util.py" in final_tel["files_inspected"]
            assert final_tel["files_modified"] == []
            assert [e for e in events if e["type"] == "run_complete"][0]["status"] == "completed"

        asyncio.run(scenario())


def test_plan_mode_waits_for_approval_then_executes_in_agent_mode(tmp_path: Path) -> None:
    plan_json = json.dumps(
        {
            "summary": "Add triple(x) helper and test",
            "scope_estimate": "small (2 files)",
            "affected_files": ["math_util.py", "test_math_util.py"],
            "steps": [
                {"id": 1, "title": "Add triple(x)", "detail": "Append helper", "target_files": ["math_util.py"]},
                {"id": 2, "title": "Run pytest", "detail": "Verify", "target_files": ["test_math_util.py"]},
            ],
            "risks": ["None"],
            "verification": "pytest passes",
        }
    )
    replies = [
        # Planning step 1: inspect file (allowed) + attempt write (blocked!)
        '```tool_call\n{"tool":"read_file","arguments":{"path":"math_util.py"}}\n```\n'
        '```tool_call\n{"tool":"edit_file","arguments":{"path":"math_util.py","target":"x * 2","replacement":"x * 99"}}\n```',
        # Planning step 2: emit structured ```plan block -> pauses for user approval!
        f"Here is the plan:\n```plan\n{plan_json}\n```",
        # After approval (now AGENT mode): edit file
        '```tool_call\n{"tool":"edit_file","arguments":{"path":"math_util.py","target":"return x * 2","replacement":"return x * 2\\n\\ndef triple(x):\\n    return x * 3"}}\n```',
        # Run tests
        '```tool_call\n{"tool":"run_tests","arguments":{"framework":"pytest","target":"test_math_util.py"}}\n```',
        # Final summary
        "Plan executed and tests passed!",
    ]

    with _ScriptedOllama(replies) as stub:
        ws, tm, agent = _setup_env(tmp_path, stub.base_url)

        async def scenario() -> None:
            events: list[dict[str, Any]] = []
            try:
                async for ev in agent.execute_run(
                    task="Add triple(x) helper",
                    mode="plan",
                    auto_approve=True,
                ):
                    events.append(ev)
                    if ev["type"] == "plan_ready":
                        assert ev["plan"]["scope_estimate"] == "small (2 files)"
                        assert len(ev["plan"]["steps"]) == 2
                        # File MUST NOT have been edited before plan approval!
                        assert "triple" not in (ws / "math_util.py").read_text(encoding="utf-8")
                        agent.approve_plan(ev["run_id"], execute=True)
            finally:
                await tm.shutdown_all()

            assert any(e["type"] == "plan_approved" and e["mode"] == "agent" for e in events)
            assert "def triple(x):" in (ws / "math_util.py").read_text(encoding="utf-8")
            assert "x * 99" not in (ws / "math_util.py").read_text(encoding="utf-8")

            final_tel = [e["telemetry"] for e in events if e["type"] == "telemetry_update"][-1]
            assert "math_util.py" in final_tel["files_inspected"]
            assert "math_util.py" in final_tel["files_modified"]
            assert len(final_tel["test_results"]) == 1 and final_tel["test_results"][0]["ok"] is True
            assert all(s["status"] == "done" for s in final_tel["plan"]["steps"])

        asyncio.run(scenario())


def test_agent_mode_pause_resume_and_elevated_command_approval(tmp_path: Path) -> None:
    replies = [
        # Elevated command MUST prompt even when auto_approve=True!
        '```tool_call\n{"tool":"execute_terminal","arguments":{"command":"sudo whoami"}}\n```',
        # Next step tests pause/resume cleanly
        '```tool_call\n{"tool":"read_file","arguments":{"path":"math_util.py"}}\n```',
        "Completed safely.",
    ]

    with _ScriptedOllama(replies) as stub:
        _, tm, agent = _setup_env(tmp_path, stub.base_url)

        async def scenario() -> None:
            events: list[dict[str, Any]] = []
            saw_pause = False

            async def resume_later(rid: str) -> None:
                await asyncio.sleep(0.15)
                agent.resume_run(rid)

            try:
                async for ev in agent.execute_run(
                    task="Check privileges and inspect file",
                    mode="agent",
                    auto_approve=True,
                ):
                    events.append(ev)
                    if ev["type"] == "approval_required":
                        assert ev["approval"]["risk"] == "high"
                        assert ev["approval"]["always_confirm"] is True
                        assert "sudo" in (ev["approval"]["risk_reason"] or "").lower()
                        agent.resolve_approval(ev["run_id"], ev["approval"]["approval_id"], "deny")
                        # Trigger pause before the next iteration!
                        agent.pause_run(ev["run_id"])
                        asyncio.create_task(resume_later(ev["run_id"]))
                    elif ev["type"] == "paused":
                        saw_pause = True
            finally:
                await tm.shutdown_all()

            assert saw_pause is True
            assert any(e["type"] == "resumed" for e in events)
            assert [e for e in events if e["type"] == "run_complete"][0]["status"] == "completed"

        asyncio.run(scenario())


def test_plan_parser_fallback_from_prose() -> None:
    prose = "Plan overview.\n\n1. Inspect main.py\n2. Update function\n3. Run pytest\n"
    plan = parse_execution_plan(prose)
    assert len(plan.steps) == 3
    assert plan.steps[0].title == "Inspect main.py"
