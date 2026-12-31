"""End-to-end tests for the model abstraction layer, Ollama API, and streaming chat."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, validate_localhost_url
from app.main import create_app


class _StubOllamaServer:
    """In-test loopback HTTP server implementing Ollama's local API endpoints."""

    def __init__(self) -> None:
        self.models: list[dict[str, Any]] = [
            {
                "name": "qwen2.5-coder:1.5b",
                "size": 986_000_000,
                "modified_at": "2026-12-30T10:00:00Z",
                "digest": "sha256:abc123",
                "details": {
                    "family": "qwen2",
                    "parameter_size": "1.5B",
                    "quantization_level": "Q4_K_M",
                    "format": "gguf",
                },
            }
        ]
        self.running: list[dict[str, Any]] = [
            {
                "name": "qwen2.5-coder:1.5b",
                "size": 1_200_000_000,
                "size_vram": 0,
                "details": {"parameter_size": "1.5B", "quantization_level": "Q4_K_M"},
            }
        ]
        self.last_chat_payload: dict[str, Any] | None = None
        parent = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                return

            def _json(self, code: int, body: dict[str, Any]) -> None:
                raw = json.dumps(body).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self) -> None:
                if self.path == "/api/version":
                    self._json(200, {"version": "0.5.7"})
                elif self.path == "/api/tags":
                    self._json(200, {"models": parent.models})
                elif self.path == "/api/ps":
                    self._json(200, {"models": parent.running})
                else:
                    self._json(404, {"error": "not found"})

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length).decode("utf-8") or "{}")

                if self.path == "/api/pull":
                    name = payload.get("name", "")
                    if not name:
                        self._json(400, {"error": "missing name"})
                        return
                    self.send_response(200)
                    self.send_header("Content-Type", "application/x-ndjson")
                    self.end_headers()
                    events = [
                        {"status": "pulling manifest"},
                        {"status": "downloading", "digest": "sha256:def456", "completed": 500, "total": 1000},
                        {"status": "downloading", "digest": "sha256:def456", "completed": 1000, "total": 1000},
                        {"status": "success"},
                    ]
                    for ev in events:
                        self.wfile.write((json.dumps(ev) + "\n").encode("utf-8"))
                        self.wfile.flush()
                    if not any(m["name"] == name for m in parent.models):
                        parent.models.append(
                            {
                                "name": name,
                                "size": 1_900_000_000,
                                "details": {"family": "qwen2", "parameter_size": "3B", "quantization_level": "Q4_K_M"},
                            }
                        )
                elif self.path == "/api/chat":
                    parent.last_chat_payload = payload
                    model = payload.get("model", "")
                    if not any(m["name"] == model for m in parent.models):
                        self._json(404, {"error": f"model '{model}' not found"})
                        return
                    self.send_response(200)
                    self.send_header("Content-Type", "application/x-ndjson")
                    self.end_headers()
                    chunks = [
                        {"model": model, "message": {"role": "assistant", "content": "Hello "}, "done": False},
                        {"model": model, "message": {"role": "assistant", "content": "from local Ollama!"}, "done": False},
                        {
                            "model": model,
                            "message": {"role": "assistant", "content": ""},
                            "done": True,
                            "eval_count": 6,
                            "eval_duration": 200_000_000,
                            "load_duration": 150_000_000,
                        },
                    ]
                    for ch in chunks:
                        self.wfile.write((json.dumps(ch) + "\n").encode("utf-8"))
                        self.wfile.flush()
                else:
                    self._json(404, {"error": "not found"})

            def do_DELETE(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
                if self.path == "/api/delete":
                    name = payload.get("name", "")
                    before = len(parent.models)
                    parent.models = [m for m in parent.models if m["name"] != name]
                    if len(parent.models) == before:
                        self._json(404, {"error": "model not found"})
                    else:
                        self._json(200, {})
                else:
                    self._json(404, {"error": "not found"})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base_url = f"http://127.0.0.1:{self.server.server_port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self) -> _StubOllamaServer:
        self.thread.start()
        return self

    def __exit__(self, *args: object) -> None:
        self.server.shutdown()
        self.server.server_close()


def _settings(tmp_path: Path, ollama_url: str) -> Settings:
    return Settings(
        app_name="Offline AI IDE",
        app_version="0.1.0",
        offline_mode=True,
        host="127.0.0.1",
        port=8000,
        log_level="WARNING",
        db_path=tmp_path / "models_test.db",
        ollama_base_url=ollama_url,
        default_provider="ollama",
        cors_origins=["http://127.0.0.1:5173"],
    )


def test_rejects_external_inference_urls() -> None:
    assert validate_localhost_url("http://127.0.0.1:11434/") == "http://127.0.0.1:11434"
    assert validate_localhost_url("http://localhost:11434") == "http://localhost:11434"
    with pytest.raises(ValueError, match="External inference URLs are disallowed"):
        validate_localhost_url("https://api.openai.com/v1")
    with pytest.raises(ValueError, match="External inference URLs are disallowed"):
        validate_localhost_url("http://192.168.1.50:11434")


def test_models_list_default_pull_delete_and_chat_stream(tmp_path: Path) -> None:
    with _StubOllamaServer() as stub:
        app = create_app(_settings(tmp_path, stub.base_url))
        with TestClient(app) as client:
            # 1. Status & installed list read live from Ollama
            status_resp = client.get("/api/models/status")
            assert status_resp.status_code == 200
            assert status_resp.json()["provider"]["running"] is True
            assert status_resp.json()["provider"]["version"] == "0.5.7"
            assert status_resp.json()["default_model"] is None

            list_resp = client.get("/api/models")
            assert list_resp.status_code == 200
            models = list_resp.json()["models"]
            assert len(models) == 1
            assert models[0]["name"] == "qwen2.5-coder:1.5b"
            assert models[0]["loaded"] is True

            # 2. Set default model persisted in SQLite
            default_resp = client.put("/api/models/default", json={"model": "qwen2.5-coder:1.5b"})
            assert default_resp.status_code == 200
            assert default_resp.json()["default_model"] == "qwen2.5-coder:1.5b"
            assert client.get("/api/models/status").json()["default_model"] == "qwen2.5-coder:1.5b"

            # 3. Stream chat generation with attached file context
            with client.stream(
                "POST",
                "/api/chat/stream",
                json={
                    "messages": [{"role": "user", "content": "Say hello"}],
                    "attached_file": {"path": "main.py", "content": "print('hi')"},
                },
            ) as resp:
                assert resp.status_code == 200
                events = [json.loads(line) for line in resp.iter_lines() if line.strip()]

            deltas = "".join(e["content"] for e in events if e["type"] == "delta")
            assert deltas == "Hello from local Ollama!"
            done = [e for e in events if e["type"] == "done"][0]
            assert done["tokens_per_sec"] == 30.0
            assert stub.last_chat_payload is not None
            assert "main.py" in stub.last_chat_payload["messages"][0]["content"]

            # 4. Pull a new model with streaming progress
            with client.stream("POST", "/api/models/pull", json={"name": "qwen2.5-coder:3b"}) as resp:
                assert resp.status_code == 200
                pull_events = [json.loads(line) for line in resp.iter_lines() if line.strip()]

            assert any(e.get("percent") == 50.0 for e in pull_events)
            assert pull_events[-1]["done"] is True
            assert len(client.get("/api/models").json()["models"]) == 2

            # 5. Delete default model clears SQLite default
            del_resp = client.delete("/api/models/qwen2.5-coder:1.5b")
            assert del_resp.status_code == 200
            assert del_resp.json()["cleared_default"] is True
            assert client.get("/api/models/status").json()["default_model"] is None

            # 6. Deleting missing model returns 404
            missing_resp = client.delete("/api/models/does-not-exist:latest")
            assert missing_resp.status_code == 404


def test_unreachable_ollama_returns_graceful_error(tmp_path: Path) -> None:
    # Port 1 on loopback is guaranteed closed/refused on dev hosts.
    app = create_app(_settings(tmp_path, "http://127.0.0.1:1"))
    with TestClient(app) as client:
        resp = client.get("/api/models")
        assert resp.status_code == 200
        body = resp.json()
        assert body["provider"]["running"] is False
        assert body["models"] == []
        assert body["provider"]["error"]
