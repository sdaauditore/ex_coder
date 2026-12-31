"""Real Git repository integration, checkpoint/restore, proposed diff, and AI code review tests."""

from __future__ import annotations

import asyncio
import json
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from app.agent import AgentRunManager
from app.config import Settings
from app.db.database import Database
from app.main import create_app
from app.models.manager import ModelManager
from app.models.ollama import OllamaProvider
from app.tools.filesystem import FilesystemWorkspaceService
from app.tools.git import GitService
from app.tools.terminal import TerminalProcessManager


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=str(cwd), check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _init_repo(repo: Path) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.email", "test@offline.local")
    _git(repo, "config", "user.name", "Offline Test")
    (repo / "app.py").write_text("def greet(name):\n    return f'hi {name}'\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "initial commit")


class _ReviewOllama:
    def __init__(self, reply: str) -> None:
        self.reply = reply
        parent = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                return

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                _ = self.rfile.read(length)
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson")
                self.end_headers()
                self.wfile.write((json.dumps({"message": {"role": "assistant", "content": parent.reply}, "done": False}) + "\n").encode())
                self.wfile.write((json.dumps({"message": {"role": "assistant", "content": ""}, "done": True}) + "\n").encode())
                self.wfile.flush()

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base_url = f"http://127.0.0.1:{self.server.server_port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self) -> _ReviewOllama:
        self.thread.start()
        return self

    def __exit__(self, *args: object) -> None:
        self.server.shutdown()
        self.server.server_close()


def test_real_git_workflow_and_ai_code_review(tmp_path: Path) -> None:
    repo = tmp_path / "real_repo"
    _init_repo(repo)
    non_repo = tmp_path / "plain_dir"
    non_repo.mkdir()

    review_reply = """```json
{
  "summary": "Found one security issue involving eval.",
  "findings": [
    {
      "severity": "critical",
      "category": "security",
      "file": "app.py",
      "line": 3,
      "title": "Unsafe eval usage",
      "description": "eval() executes arbitrary code.",
      "suggestion": "Remove eval and parse input safely."
    }
  ]
}
```"""

    with _ReviewOllama(review_reply) as stub:
        settings = Settings(
            app_name="Offline AI IDE",
            app_version="0.1.0",
            offline_mode=True,
            host="127.0.0.1",
            port=8000,
            log_level="WARNING",
            db_path=tmp_path / "git_test.db",
            ollama_base_url=stub.base_url,
            default_provider="ollama",
            cors_origins=["http://127.0.0.1:5173"],
        )
        app = create_app(settings)
        with TestClient(app) as client:
            # Non-repo detected cleanly
            client.post("/api/fs/workspace/open", json={"path": str(non_repo)})
            assert client.get("/api/git/status").json()["is_repo"] is False

            # Open real Git repo
            client.post("/api/fs/workspace/open", json={"path": str(repo)})
            st = client.get("/api/git/status").json()
            assert st["is_repo"] is True
            assert st["branch"] == "main"
            assert st["clean"] is True

            # Modify file & add untracked file
            (repo / "app.py").write_text(
                "def greet(name):\n    return eval(name)\n",
                encoding="utf-8",
            )
            (repo / "new.txt").write_text("untracked\n", encoding="utf-8")

            st2 = client.get("/api/git/status").json()
            assert any(f["path"] == "app.py" for f in st2["unstaged"])
            assert any(f["path"] == "new.txt" for f in st2["untracked"])

            # Diff shows real change
            diff = client.get("/api/git/diff", params={"path": "app.py"}).json()["diff"]
            assert "-    return f'hi {name}'" in diff
            assert "+    return eval(name)" in diff

            # AI Code Review analyzes the real diff
            client.put("/api/models/default", json={"model": "qwen2.5-coder:1.5b"})
            review = client.post("/api/git/review", json={"staged": False}).json()
            assert len(review["findings"]) == 1
            assert review["findings"][0]["category"] == "security"
            assert review["findings"][0]["severity"] == "critical"

            # Stage, unstage, re-stage, commit
            assert len(client.post("/api/git/stage", json={"paths": ["app.py"]}).json()["staged"]) == 1
            assert len(client.post("/api/git/unstage", json={"paths": ["app.py"]}).json()["staged"]) == 0
            client.post("/api/git/stage", json={"paths": ["app.py", "new.txt"]})
            commit_res = client.post("/api/git/commit", json={"message": "update app and add new.txt"}).json()
            assert commit_res["commit"]
            log = client.get("/api/git/log").json()["commits"]
            assert log[0]["subject"] == "update app and add new.txt"

            # Revert requires confirm=True
            (repo / "app.py").write_text("corrupted\n", encoding="utf-8")
            assert client.post("/api/git/revert", json={"path": "app.py", "confirm": False}).status_code == 400
            assert client.post("/api/git/revert", json={"path": "app.py", "confirm": True}).status_code == 200
            assert "eval(name)" in (repo / "app.py").read_text(encoding="utf-8")


def test_agent_auto_checkpoint_proposed_diff_and_restore(tmp_path: Path) -> None:
    repo = tmp_path / "cp_repo"
    _init_repo(repo)
    original_content = (repo / "app.py").read_text(encoding="utf-8")

    # Simulate an agent edit_file call
    with _ReviewOllama(
        '```tool_call\n{"tool":"edit_file","arguments":{"path":"app.py","target":"hi {name}","replacement":"hello {name}"}}\n```'
    ) as stub:
        db = Database(tmp_path / "cp.db")
        db.initialize("0.1.0")
        fs = FilesystemWorkspaceService(db)
        fs.open_workspace(str(repo))
        tm = TerminalProcessManager()
        git_svc = GitService(db, tmp_path / "checkpoints")
        mm = ModelManager(db)
        mm.register_provider(OllamaProvider(base_url=stub.base_url))
        mm.set_default_model("qwen2.5-coder:1.5b")
        agent = AgentRunManager(mm, fs, tm, git_service=git_svc)

        async def scenario() -> None:
            events: list[dict[str, Any]] = []
            try:
                async for ev in agent.execute_run(task="Change hi to hello", mode="agent", max_iterations=1):
                    events.append(ev)
                    if ev["type"] == "approval_required":
                        # Verify proposed diff is shown BEFORE approving!
                        pdiff = ev["approval"].get("proposed_diff") or ""
                        assert "-    return f'hi {name}'" in pdiff
                        assert "+    return f'hello {name}'" in pdiff
                        agent.resolve_approval(ev["run_id"], ev["approval"]["approval_id"], "approve")
            finally:
                await tm.shutdown_all()

            cp_events = [e for e in events if e["type"] == "checkpoint_created"]
            assert len(cp_events) == 1
            cp_id = cp_events[0]["checkpoint"]["id"]
            assert "hello {name}" in (repo / "app.py").read_text(encoding="utf-8")

            # Restore checkpoint brings back exact original content!
            git_svc.restore_checkpoint(repo, cp_id, confirm=True)
            assert (repo / "app.py").read_text(encoding="utf-8") == original_content

        asyncio.run(scenario())
