"""Configuration loader for the Offline AI IDE backend.

Reads defaults from ``config/default.json`` and allows overriding via
environment variables (prefixed with ``OFFLINE_IDE_``) or a local ``.env`` file.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from dotenv import load_dotenv

# Resolve repository root relative to backend/app/config.py
BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config" / "default.json"

LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})

# Load optional .env files without overriding already-set environment variables
load_dotenv(PROJECT_ROOT / ".env", override=False)
load_dotenv(BACKEND_DIR / ".env", override=False)


def _load_default_json(path: Path = DEFAULT_CONFIG_PATH) -> dict[str, Any]:
    if not path.is_file():
        return {}
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _parse_bool(value: str | bool | None, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_origins(raw: str | None, default: list[str]) -> list[str]:
    if raw is None or not raw.strip():
        return list(default)
    return [origin.strip() for origin in raw.split(",") if origin.strip()]


def validate_localhost_url(url: str) -> str:
    """Ensure an inference endpoint uses HTTP on loopback (localhost) only."""
    cleaned = url.strip().rstrip("/")
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError(f"Unsupported scheme for local model endpoint: {url!r}")
    if parsed.hostname not in LOCAL_HOSTS:
        raise ValueError(
            f"External inference URLs are disallowed ({url!r}). "
            "Only localhost / 127.0.0.1 / ::1 endpoints are permitted."
        )
    return cleaned


@dataclass(frozen=True)
class Settings:
    """Immutable runtime settings for the backend service."""

    app_name: str
    app_version: str
    offline_mode: bool
    host: str
    port: int
    log_level: str
    db_path: Path
    ollama_base_url: str = "http://127.0.0.1:11434"
    default_provider: str = "ollama"
    cors_origins: list[str] = field(default_factory=list)


def load_settings(config_path: Path = DEFAULT_CONFIG_PATH) -> Settings:
    """Build ``Settings`` from ``config/default.json`` and environment variables."""
    raw = _load_default_json(config_path)
    app_cfg = raw.get("app", {})
    backend_cfg = raw.get("backend", {})
    db_cfg = raw.get("database", {})
    models_cfg = raw.get("models", {})

    default_db_rel = db_cfg.get("path", "data/offline_ai_ide.db")
    db_path_raw = os.getenv("OFFLINE_IDE_DB_PATH", default_db_rel)
    db_path = Path(db_path_raw)
    if not db_path.is_absolute():
        db_path = (PROJECT_ROOT / db_path).resolve()

    default_origins = backend_cfg.get(
        "corsOrigins",
        [
            "http://127.0.0.1:5173",
            "http://localhost:5173",
            "tauri://localhost",
            "http://tauri.localhost",
        ],
    )

    ollama_url = validate_localhost_url(
        os.getenv(
            "OFFLINE_IDE_OLLAMA_BASE_URL",
            str(models_cfg.get("ollamaBaseUrl", "http://127.0.0.1:11434")),
        )
    )

    return Settings(
        app_name=str(app_cfg.get("name", "Offline AI IDE")),
        app_version=str(app_cfg.get("version", "0.1.0")),
        offline_mode=_parse_bool(
            os.getenv("OFFLINE_IDE_OFFLINE_MODE"),
            bool(app_cfg.get("offlineMode", True)),
        ),
        host=os.getenv("OFFLINE_IDE_HOST", str(backend_cfg.get("host", "127.0.0.1"))),
        port=int(os.getenv("OFFLINE_IDE_PORT", str(backend_cfg.get("port", 8000)))),
        log_level=os.getenv(
            "OFFLINE_IDE_LOG_LEVEL", str(backend_cfg.get("logLevel", "INFO"))
        ).upper(),
        db_path=db_path,
        ollama_base_url=ollama_url,
        default_provider=str(models_cfg.get("defaultProvider", "ollama")),
        cors_origins=_parse_origins(
            os.getenv("OFFLINE_IDE_CORS_ORIGINS"),
            list(default_origins),
        ),
    )
