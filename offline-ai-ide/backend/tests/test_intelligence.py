"""Tests for offline Tree-sitter project indexing, incremental updates, and SQLite project memory."""

from __future__ import annotations

import asyncio
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from app.agent import AgentRunManager
from app.config import Settings
from app.db.database import Database
from app.indexing import ProjectIndexer, ProjectMemoryStore
from app.models.manager import ModelManager
from app.models.ollama import OllamaProvider
from app.tools.filesystem import FilesystemWorkspaceService
from app.tools.terminal import TerminalProcessManager


def _make_app(tmp_path: Path):
    settings = Settings(
        app_name="Offline AI IDE",
        app_version="0.1.0",
        offline_mode=True,
        host="127.0.0.1",
        port=8000,
        log_level="WARNING",
        db_path=tmp_path / "intel_test.db",
        ollama_base_url="http://127.0.0.1:11434",
        default_provider="ollama",
        cors_origins=["http://127.0.0.1:5173"],
    )
    from app.main import create_app
    return create_app(settings)


def test_incremental_indexing_and_symbol_extraction(tmp_path: Path) -> None:
    ws = tmp_path / "multi_lang_proj"
    ws.mkdir()
    (ws / "requirements.txt").write_text("fastapi>=0.115\npytest>=8.0\n", encoding="utf-8")
    (ws / "package.json").write_text(
        json.dumps({"dependencies": {"react": "^19.0.0"}, "devDependencies": {"vite": "^6.0.0", "typescript": "^5.7.0"}}),
        encoding="utf-8",
    )
    (ws / "tsconfig.json").write_text("{}", encoding="utf-8")
    (ws / "app.py").write_text(
        "class OrderService:\n    def calculate_total(self, price: float) -> float:\n        return price * 1.1\n\ndef helper():\n    pass\n",
        encoding="utf-8",
    )
    (ws / "ui.tsx").write_text(
        "export interface UserCardProps { name: string }\nexport function UserCard(props: UserCardProps) { return null; }\n",
        encoding="utf-8",
    )
    (ws / "util.js").write_text(
        "export const formatPrice = (n) => `$${n.toFixed(2)}`;\n",
        encoding="utf-8",
    )

    app = _make_app(tmp_path)
    with TestClient(app) as client:
        client.post("/api/fs/workspace/open", json={"path": str(ws)})

        # 1. Full initial index
        res1 = client.post("/api/index/run", json={"incremental": True}).json()
        assert res1["total_files"] == 6
        assert res1["files_indexed"] == 6
        assert res1["files_skipped_unchanged"] == 0
        assert "tree-sitter" in res1["parsers_used"]
        assert "FastAPI" in res1["frameworks"]
        assert "React" in res1["frameworks"]
        assert "Vite" in res1["frameworks"]
        assert "TypeScript" in res1["frameworks"]
        assert "requirements.txt" in res1["dependency_files"]
        assert "package.json" in res1["dependency_files"]
        assert "tsconfig.json" in res1["config_files"]

        # Verify symbol search finds Python class/method, TS interface/function, JS arrow fn
        syms = client.get("/api/index/search", params={"q": "OrderService"}).json()["symbols"]
        assert any(s["name"] == "OrderService" and s["kind"] == "class" and s["parser"] == "tree-sitter" for s in syms)
        syms_m = client.get("/api/index/search", params={"q": "calculate_total"}).json()["symbols"]
        assert any(s["parent_name"] == "OrderService" and s["kind"] == "method" for s in syms_m)
        syms_ts = client.get("/api/index/search", params={"q": "UserCardProps"}).json()["symbols"]
        assert any(s["kind"] == "interface" for s in syms_ts)
        syms_js = client.get("/api/index/search", params={"q": "formatPrice"}).json()["symbols"]
        assert any(s["kind"] == "function" for s in syms_js)

        # 2. Incremental re-index with zero changes skips all 6 files
        res2 = client.post("/api/index/run", json={"incremental": True}).json()
        assert res2["files_indexed"] == 0
        assert res2["files_skipped_unchanged"] == 6

        # 3. Modify 1 file -> only 1 file re-indexed!
        time.sleep(0.02)
        (ws / "app.py").write_text("class BillingService:\n    pass\n", encoding="utf-8")
        res3 = client.post("/api/index/run", json={"incremental": True}).json()
        assert res3["files_indexed"] == 1
        assert res3["files_skipped_unchanged"] == 5
        assert client.get("/api/index/search", params={"q": "OrderService"}).json()["symbols"] == []
        assert len(client.get("/api/index/search", params={"q": "BillingService"}).json()["symbols"]) == 1

        # 4. Delete 1 file -> removed from index incrementally!
        (ws / "util.js").unlink()
        res4 = client.post("/api/index/run", json={"incremental": True}).json()
        assert res4["files_removed"] == 1
        assert res4["total_files"] == 5


def test_real_offline_ai_ide_workspace_indexing(tmp_path: Path) -> None:
    real_repo = Path(r"d:\AntiGravity\Codex\offline-ai-ide")
    if not real_repo.is_dir():
        return

    db = Database(tmp_path / "real_idx.db")
    db.initialize("0.1.0")
    mem = ProjectMemoryStore(db)
    indexer = ProjectIndexer(db, mem)

    res = indexer.index_workspace(real_repo, incremental=True)
    assert res["total_files"] >= 30
    assert res["total_symbols"] >= 50
    assert "python" in res["languages"]
    assert "typescript" in res["languages"]
    assert "FastAPI" in res["frameworks"]
    assert "React" in res["frameworks"]
    assert "Tailwind CSS" in res["frameworks"]
    assert "tree-sitter" in res["parsers_used"]

    # Second incremental scan skips unchanged files cleanly
    res2 = indexer.index_workspace(real_repo, incremental=True)
    assert res2["files_indexed"] == 0
    assert res2["files_skipped_unchanged"] == res["files_scanned"]

    # Auto-generated architecture memory entry was saved
    mems = mem.list_entries(real_repo, category="architecture")
    assert len(mems) >= 1
    assert "FastAPI" in mems[0]["content"]


def test_memory_crud_and_agent_context_injection(tmp_path: Path) -> None:
    ws = tmp_path / "mem_ws"
    ws.mkdir()
    (ws / "service.py").write_text("class InvoiceEngine:\n    pass\n", encoding="utf-8")

    captured_system: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            captured_system.append(payload["messages"][0]["content"])
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.end_headers()
            self.wfile.write((json.dumps({"message": {"role": "assistant", "content": "Done."}, "done": False}) + "\n").encode())
            self.wfile.write((json.dumps({"message": {"role": "assistant", "content": ""}, "done": True}) + "\n").encode())
            self.wfile.flush()

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        db = Database(tmp_path / "mem.db")
        db.initialize("0.1.0")
        fs = FilesystemWorkspaceService(db)
        fs.open_workspace(str(ws))
        tm = TerminalProcessManager()
        mem = ProjectMemoryStore(db)
        indexer = ProjectIndexer(db, mem)
        indexer.index_workspace(ws)

        # Memory CRUD
        e1 = mem.add_entry(ws, category="user_instruction", title="Type Hints", content="Always use strict Python type hints.")
        e2 = mem.add_entry(ws, category="convention", title="Logging", content="Use structured logging instead of print.")
        updated = mem.update_entry(e1["id"], content="Always use strict Python 3.11+ type hints.")
        assert "3.11+" in updated["content"]

        # Retrieve context prior to agent run
        mm = ModelManager(db)
        mm.register_provider(OllamaProvider(base_url=f"http://127.0.0.1:{server.server_port}"))
        mm.set_default_model("qwen2.5-coder:1.5b")
        agent = AgentRunManager(mm, fs, tm, memory_store=mem, project_indexer=indexer)

        async def scenario() -> None:
            try:
                async for _ in agent.execute_run(task="Explain InvoiceEngine", mode="ask"):
                    pass
            finally:
                await tm.shutdown_all()

        asyncio.run(scenario())

        assert captured_system
        assert "Always use strict Python 3.11+ type hints." in captured_system[0]
        assert "Use structured logging" in captured_system[0]
        assert "InvoiceEngine" in captured_system[0]

        # Delete & Clear safety
        assert mem.delete_entry(e2["id"]) is True
        try:
            mem.clear_memory(ws, confirm=False)
            raise AssertionError("Expected ValueError without confirm=True")
        except ValueError:
            pass
        assert mem.clear_memory(ws, confirm=True) >= 1
    finally:
        server.shutdown()
        server.server_close()
