"""Tests for structured tool-call parsing, all 12 real tools, and autonomous agent loops."""

from __future__ import annotations

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from app.agent import (
    AgentRunManager,
    AgentToolExecutor,
    TOOL_DEFINITIONS,
    parse_tool_calls,
    validate_tool_call,
)
from app.db.database import Database
from app.models.manager import ModelManager
from app.models.ollama import OllamaProvider
from app.tools.filesystem import FilesystemWorkspaceService
from app.tools.terminal import TerminalProcessManager


def test_tool_call_parser_formats_and_validation() -> None:
    # 1. Primary ```tool_call block
    p1 = parse_tool_calls('Let me check.\n```tool_call\n{"tool":"read_file","arguments":{"path":"a.py"}}\n```')
    assert p1.parse_error is None
    assert len(p1.calls) == 1
    assert p1.calls[0].tool == "read_file"
    assert validate_tool_call(p1.calls[0]) is None

    # 2. XML <tool_call> format (Qwen / Hermes style)
    p2 = parse_tool_calls('<tool_call>{"tool":"list_directory","arguments":{}}</tool_call>')
    assert len(p2.calls) == 1 and validate_tool_call(p2.calls[0]) is None

    # 3. ```json fallback containing tool object
    p3 = parse_tool_calls('```json\n{"tool":"search_files","arguments":{"query":"main"}}\n```')
    assert len(p3.calls) == 1 and p3.calls[0].tool == "search_files"

    # 4. Malformed JSON produces parse_error for recovery
    p4 = parse_tool_calls('```tool_call\n{bad json}\n```')
    assert p4.parse_error is not None

    # 5. Missing required arg & unknown tool
    p5 = parse_tool_calls('```tool_call\n{"tool":"read_file","arguments":{}}\n```')
    assert "missing required argument 'path'" in (validate_tool_call(p5.calls[0]) or "")

    p6 = parse_tool_calls('```tool_call\n{"tool":"fly_to_mars","arguments":{}}\n```')
    assert "Unknown tool" in (validate_tool_call(p6.calls[0]) or "")

    # 6. Plain prose answer returns 0 calls
    p7 = parse_tool_calls("All done! Tests passed.")
    assert p7.calls == [] and p7.parse_error is None


def test_all_12_real_tools(tmp_path: Path) -> None:
    ws = tmp_path / "tools_ws"
    ws.mkdir()
    db = Database(tmp_path / "tools.db")
    db.initialize("0.1.0")
    fs = FilesystemWorkspaceService(db)
    fs.open_workspace(str(ws))
    tm = TerminalProcessManager()
    executor = AgentToolExecutor(fs, tm)

    async def scenario() -> None:
        try:
            assert len(TOOL_DEFINITIONS) == 12

            # create_file & read_file & list_directory
            r = await executor.execute("create_file", {"path": "calc.py", "content": "def add(a, b):\n    return a - b\n"})
            assert r.ok and (ws / "calc.py").exists()

            r = await executor.execute("list_directory", {})
            assert r.ok and "calc.py" in r.output

            r = await executor.execute("read_file", {"path": "calc.py", "start_line": 1, "end_line": 2})
            assert r.ok and "a - b" in r.output

            # edit_file (real bug fix!)
            r = await executor.execute("edit_file", {"path": "calc.py", "target": "a - b", "replacement": "a + b"})
            assert r.ok and "a + b" in (ws / "calc.py").read_text(encoding="utf-8")

            # search_files & search_code
            r = await executor.execute("search_files", {"query": "calc"})
            assert r.ok and "calc.py" in r.output
            r = await executor.execute("search_code", {"query": "def add"})
            assert r.ok and "calc.py:1:" in r.output

            # write_file (create a pytest test file)
            r = await executor.execute(
                "write_file",
                {"path": "test_calc.py", "content": "from calc import add\ndef test_add():\n    assert add(2, 3) == 5\n"},
            )
            assert r.ok

            # execute_python (inline and script)
            r = await executor.execute("execute_python", {"code": "from calc import add; print('SUM:', add(4, 6))"})
            assert r.ok and "SUM: 10" in r.output

            # run_tests (real pytest!)
            r = await executor.execute("run_tests", {"framework": "pytest", "target": "test_calc.py"})
            assert r.ok and "1 passed" in r.output

            # execute_terminal (real shell command)
            r = await executor.execute("execute_terminal", {"command": "python -c \"print('TERM_AGENT_OK')\""})
            assert r.ok and "TERM_AGENT_OK" in r.output

            # inspect_git (gracefully reports non-repo or runs git status)
            r = await executor.execute("inspect_git", {"action": "status"})
            assert isinstance(r.ok, bool)

            # delete_file
            r = await executor.execute("delete_file", {"path": "test_calc.py"})
            assert r.ok and not (ws / "test_calc.py").exists()

            # Security check: traversal blocked
            r = await executor.execute("read_file", {"path": "../secret.txt"})
            assert not r.ok
        finally:
            await tm.shutdown_all()

    asyncio.run(scenario())


class _ScriptedLoopbackOllama:
    """Drives a real create -> run (ZeroDivisionError) -> edit fix -> re-run -> complete loop."""

    def __init__(self, responses: list[str]) -> None:
        self.responses = list(responses)
        self.call_index = 0
        self.seen_observations: list[str] = []
        parent = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                return

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
                msgs = payload.get("messages", [])
                if msgs and msgs[-1]["role"] == "user":
                    parent.seen_observations.append(msgs[-1]["content"])

                reply = parent.responses[min(parent.call_index, len(parent.responses) - 1)]
                parent.call_index += 1

                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson")
                self.end_headers()
                chunk = {"message": {"role": "assistant", "content": reply}, "done": False}
                done = {"message": {"role": "assistant", "content": ""}, "done": True, "eval_count": 10, "eval_duration": 100_000_000}
                self.wfile.write((json.dumps(chunk) + "\n").encode("utf-8"))
                self.wfile.write((json.dumps(done) + "\n").encode("utf-8"))
                self.wfile.flush()

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base_url = f"http://127.0.0.1:{self.server.server_port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self) -> _ScriptedLoopbackOllama:
        self.thread.start()
        return self

    def __exit__(self, *args: object) -> None:
        self.server.shutdown()
        self.server.server_close()


def test_autonomous_create_run_error_fix_loop_with_approval(tmp_path: Path) -> None:
    ws = tmp_path / "agent_proj"
    ws.mkdir()

    scripted_replies = [
        # Iteration 1: Create buggy calculator app (ZeroDivisionError!)
        'Creating app.py.\n```tool_call\n{"tool":"create_file","arguments":{"path":"app.py","content":"def divide(a, b):\\n    return a / b\\n\\nprint(\'RESULT:\', divide(10, 0))\\n"}}\n```',
        # Iteration 2: Execute app.py -> receives REAL ZeroDivisionError!
        'Running app.py.\n```tool_call\n{"tool":"execute_python","arguments":{"script_path":"app.py"}}\n```',
        # Iteration 3: Fix bug using edit_file
        'Fixing ZeroDivisionError.\n```tool_call\n{"tool":"edit_file","arguments":{"path":"app.py","target":"    return a / b","replacement":"    if b == 0:\\n        return \'cannot divide by zero\'\\n    return a / b"}}\n```',
        # Iteration 4: Re-run app.py -> succeeds!
        'Re-running app.py.\n```tool_call\n{"tool":"execute_python","arguments":{"script_path":"app.py"}}\n```',
        # Iteration 5: Final answer (no tool call)
        "Created `app.py`, detected and fixed the `ZeroDivisionError`, re-ran it, and verified clean output.",
    ]

    with _ScriptedLoopbackOllama(scripted_replies) as stub:
        db = Database(tmp_path / "agent.db")
        db.initialize("0.1.0")
        fs = FilesystemWorkspaceService(db)
        fs.open_workspace(str(ws))
        tm = TerminalProcessManager()
        mm = ModelManager(db)
        mm.register_provider(OllamaProvider(base_url=stub.base_url))
        mm.set_default_model("qwen2.5-coder:1.5b")
        agent = AgentRunManager(mm, fs, tm)

        async def scenario() -> None:
            events: list[dict[str, Any]] = []
            try:
                async for ev in agent.execute_run(
                    task="Create a small Python divider app, run it, and fix any errors.",
                    max_iterations=8,
                    auto_approve=False,
                ):
                    events.append(ev)
                    if ev["type"] == "approval_required":
                        # Approve first write individually, then approve remaining safe ops for the run.
                        decision = "approve" if ev["approval"]["tool"] == "create_file" else "approve_run"
                        agent.resolve_approval(ev["run_id"], ev["approval"]["approval_id"], decision)
            finally:
                await tm.shutdown_all()

            complete = [e for e in events if e["type"] == "run_complete"][0]
            assert complete["status"] == "completed"
            assert complete["iteration"] == 5

            # Verify REAL error observation reached the model after iteration 2!
            assert any("ZeroDivisionError" in obs for obs in stub.seen_observations)
            # Verify REAL successful re-run output!
            tool_results = [e["log"] for e in events if e["type"] == "tool_result"]
            assert len(tool_results) == 4
            assert tool_results[0]["status"] == "ok"  # create_file
            assert tool_results[1]["status"] == "error" and "ZeroDivisionError" in (tool_results[1]["error"] or "")
            assert tool_results[2]["status"] == "ok"  # edit_file
            assert tool_results[3]["status"] == "ok" and "cannot divide by zero" in tool_results[3]["output"]
            assert (ws / "app.py").is_file()

        asyncio.run(scenario())


def test_max_iterations_limit(tmp_path: Path) -> None:
    ws = tmp_path / "loop_ws"
    ws.mkdir()
    infinite_reply = ['```tool_call\n{"tool":"list_directory","arguments":{}}\n```']

    with _ScriptedLoopbackOllama(infinite_reply) as stub:
        db = Database(tmp_path / "loop.db")
        db.initialize("0.1.0")
        fs = FilesystemWorkspaceService(db)
        fs.open_workspace(str(ws))
        tm = TerminalProcessManager()
        mm = ModelManager(db)
        mm.register_provider(OllamaProvider(base_url=stub.base_url))
        mm.set_default_model("qwen2.5-coder:1.5b")
        agent = AgentRunManager(mm, fs, tm)

        async def scenario() -> None:
            events: list[dict[str, Any]] = []
            try:
                async for ev in agent.execute_run(task="Loop forever", max_iterations=2, auto_approve=True):
                    events.append(ev)
            finally:
                await tm.shutdown_all()

            complete = [e for e in events if e["type"] == "run_complete"][0]
            assert complete["status"] == "max_iterations"
            assert complete["iteration"] == 2

        asyncio.run(scenario())


def test_delete_always_prompts_denial_and_cancellation(tmp_path: Path) -> None:
    ws = tmp_path / "safety_ws"
    ws.mkdir()
    keep = ws / "important.txt"
    keep.write_text("do not delete", encoding="utf-8")

    # 1. Even with auto_approve=True, delete_file MUST request approval. Denying keeps file intact.
    replies = [
        '```tool_call\n{"tool":"delete_file","arguments":{"path":"important.txt"}}\n```',
        "Understood, I left important.txt intact since deletion was denied.",
    ]
    with _ScriptedLoopbackOllama(replies) as stub:
        db = Database(tmp_path / "deny.db")
        db.initialize("0.1.0")
        fs = FilesystemWorkspaceService(db)
        fs.open_workspace(str(ws))
        tm = TerminalProcessManager()
        mm = ModelManager(db)
        mm.register_provider(OllamaProvider(base_url=stub.base_url))
        mm.set_default_model("qwen2.5-coder:1.5b")
        agent = AgentRunManager(mm, fs, tm)

        async def deny_scenario() -> None:
            events: list[dict[str, Any]] = []
            try:
                async for ev in agent.execute_run(
                    task="Delete important.txt",
                    max_iterations=4,
                    auto_approve=True,
                ):
                    events.append(ev)
                    if ev["type"] == "approval_required":
                        assert ev["approval"]["tool"] == "delete_file"
                        assert ev["approval"]["always_confirm"] is True
                        agent.resolve_approval(ev["run_id"], ev["approval"]["approval_id"], "deny")
            finally:
                await tm.shutdown_all()

            assert any(e["type"] == "approval_required" for e in events)
            assert any(e["type"] == "tool_result" and e["log"]["status"] == "denied" for e in events)
            assert any("DENIED" in obs for obs in stub.seen_observations)
            assert keep.exists()

        asyncio.run(deny_scenario())

    # 2. Cancelling while awaiting approval terminates run cleanly with status="cancelled".
    with _ScriptedLoopbackOllama(replies) as stub:
        db = Database(tmp_path / "cancel.db")
        db.initialize("0.1.0")
        fs = FilesystemWorkspaceService(db)
        fs.open_workspace(str(ws))
        tm = TerminalProcessManager()
        mm = ModelManager(db)
        mm.register_provider(OllamaProvider(base_url=stub.base_url))
        mm.set_default_model("qwen2.5-coder:1.5b")
        agent = AgentRunManager(mm, fs, tm)

        async def cancel_scenario() -> None:
            events: list[dict[str, Any]] = []
            try:
                async for ev in agent.execute_run(
                    task="Delete important.txt",
                    max_iterations=4,
                    auto_approve=False,
                ):
                    events.append(ev)
                    if ev["type"] == "approval_required":
                        agent.cancel_run(ev["run_id"])
            finally:
                await tm.shutdown_all()

            complete = [e for e in events if e["type"] == "run_complete"][0]
            assert complete["status"] == "cancelled"
            assert keep.exists()

        asyncio.run(cancel_scenario())
