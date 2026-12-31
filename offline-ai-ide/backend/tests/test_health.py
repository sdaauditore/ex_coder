"""Tests for the FastAPI health-check endpoint and SQLite initialization."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def _make_test_settings(tmp_path: Path) -> Settings:
    return Settings(
        app_name="Offline AI IDE",
        app_version="0.1.0",
        offline_mode=True,
        host="127.0.0.1",
        port=8000,
        log_level="WARNING",
        db_path=tmp_path / "test_offline_ide.db",
        cors_origins=["http://127.0.0.1:5173"],
    )


def test_root_endpoint(tmp_path: Path) -> None:
    app = create_app(_make_test_settings(tmp_path))
    with TestClient(app) as client:
        response = client.get("/")
    assert response.status_code == 200
    body = response.json()
    assert body["service"] == "offline-ai-ide-backend"
    assert body["health"] == "/api/health"


def test_health_endpoint_initializes_sqlite(tmp_path: Path) -> None:
    settings = _make_test_settings(tmp_path)
    app = create_app(settings)
    with TestClient(app) as client:
        response = client.get("/api/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["offline_mode"] is True
    assert body["database"]["status"] == "ok"
    assert body["database"]["engine"] == "sqlite"
    assert body["database"]["schema_version"] == 2
    assert settings.db_path.is_file()
    assert body["modules"]["api"] == "ready"
    assert body["modules"]["database"] == "ready"
    assert body["modules"]["agent"] == "ready"
    assert body["modules"]["testing_tools"] == "ready"
    assert body["modules"]["security"] == "ready"
