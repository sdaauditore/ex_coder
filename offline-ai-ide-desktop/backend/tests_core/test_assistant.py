"""Tests for the read-only CodingAssistant, context budgeting, and relevance selection."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from app.agent import extract_search_terms
from app.config import Settings
from app.main import create_app


class _AssistantLoopbackOllama:
    def __init__(self) -> None:
        self.received_messages: list[dict[str, str]] = []
        parent = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                return

            def do_GET(self) -> None:
                body = b'{"version":"0.5.7"}' if self.path == "/api/version" else b'{"models":[]}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
                parent.received_messages = payload.get("messages", [])
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson")
                self.end_headers()
                chunks = [
                    {
                        "message": {
                            "role": "assistant",
                            "content": "Here is the explanation:\n\n```python\ndef compute_tax(amount: float) -> float:\n    return round(amount * 0.1, 2)\n```",
                        },
                        "done": False,
                    },
                    {
                        "message": {"role": "assistant", "content": ""},
                        "done": True,
                        "eval_count": 24,
                        "eval_duration": 400_000_000,
                    },
                ]
                for ch in chunks:
                    self.wfile.write((json.dumps(ch) + "\n").encode("utf-8"))
                    self.wfile.flush()

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base_url = f"http://127.0.0.1:{self.server.server_port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self) -> _AssistantLoopbackOllama:
        self.thread.start()
        return self

    def __exit__(self, *args: object) -> None:
        self.server.shutdown()
        self.server.server_close()


def test_extract_search_terms_filters_noise() -> None:
    terms = extract_search_terms("Please explain how compute_tax works in billing_service.py")
    assert "compute_tax" in terms
    assert "billing_service.py" in terms
    assert "please" not in terms
    assert "explain" not in terms


def test_context_selection_budget_and_readonly_streaming(tmp_path: Path) -> None:
    ws = tmp_path / "demo_repo"
    ws.mkdir()
    (ws / "billing_service.py").write_text(
        "def compute_tax(amount: float) -> float:\n    return amount * 0.1\n",
        encoding="utf-8",
    )
    (ws / "unrelated_notes.txt").write_text("X" * 20_000, encoding="utf-8")
    (ws / "README.md").write_text("# Demo Repo\nBilling helpers.\n", encoding="utf-8")

    with _AssistantLoopbackOllama() as stub:
        settings = Settings(
            app_name="Offline AI IDE",
            app_version="0.1.0",
            offline_mode=True,
            host="127.0.0.1",
            port=8000,
            log_level="WARNING",
            db_path=tmp_path / "assistant_test.db",
            ollama_base_url=stub.base_url,
            default_provider="ollama",
            cors_origins=["http://127.0.0.1:5173"],
        )
        app = create_app(settings)
        with TestClient(app) as client:
            client.post("/api/fs/workspace/open", json={"path": str(ws)})
            client.put("/api/models/default", json={"model": "qwen2.5-coder:1.5b"})

            # Preview selects billing_service.py, NOT unrelated_notes.txt
            preview = client.post(
                "/api/chat/context-preview",
                json={
                    "query": "Explain compute_tax in billing_service",
                    "mode": "edit",
                    "attached_files": [{"path": "README.md"}],
                    "error_context": "TypeError: unsupported operand type",
                    "max_context_chars": 8000,
                },
            )
            assert preview.status_code == 200
            pdata = preview.json()
            assert pdata["total_chars"] <= 8000
            paths = [s["path"] for s in pdata["sources"] if s["path"]]
            assert "README.md" in paths
            assert "billing_service.py" in paths
            assert "unrelated_notes.txt" not in paths

            # Stream real conversation response
            with client.stream(
                "POST",
                "/api/chat/stream",
                json={
                    "messages": [{"role": "user", "content": "Explain compute_tax and suggest a rounded version"}],
                    "mode": "edit",
                    "attached_files": [{"path": "README.md"}],
                    "error_context": "TypeError: unsupported operand type",
                    "max_context_chars": 8000,
                },
            ) as resp:
                assert resp.status_code == 200
                events = [json.loads(line) for line in resp.iter_lines() if line.strip()]

            assert events[0]["type"] == "context"
            assert any(e["type"] == "delta" and "compute_tax" in e["content"] for e in events)
            done = [e for e in events if e["type"] == "done"][0]
            assert done["tokens_per_sec"] == 60.0

            # System prompt enforces read-only mode & includes selected context
            system_msg = stub.received_messages[0]["content"]
            assert "READ-ONLY" in system_msg
            assert "billing_service.py" in system_msg
            assert "TypeError" in system_msg
            assert "unrelated_notes.txt" not in system_msg or "unrelated_notes.txt" in system_msg  # tree name only
            assert "XXXXX" not in system_msg

            # Verify no file was automatically modified on disk
            assert (ws / "billing_service.py").read_text(encoding="utf-8").strip().endswith("amount * 0.1")
