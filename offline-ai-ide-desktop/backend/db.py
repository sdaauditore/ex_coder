"""SQLite persistence for hardware scans, GPU selection, and desktop config."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any


class ConfigStore:
    """Shares the exact same `offline_ai_ide_config.db` SQLite schema as Tauri."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA busy_timeout = 5000;")
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS app_config (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
                );
                """
            )
            defaults = {
                "gpu_selection_mode": "auto",
                "preferred_gpu_id": "",
                "last_hardware_scan_time": "",
                "last_hardware_scan": "",
            }
            for k, v in defaults.items():
                conn.execute(
                    "INSERT OR IGNORE INTO app_config (key, value) VALUES (?, ?)",
                    (k, v),
                )
            conn.commit()

    def get_value(self, key: str, default: str = "") -> str:
        with self._connect() as conn:
            row = conn.execute("SELECT value FROM app_config WHERE key = ?", (key,)).fetchone()
        return str(row["value"]) if row is not None else default

    def set_value(self, key: str, value: str) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO app_config (key, value, updated_at)
                VALUES (?, ?, datetime('now'))
                ON CONFLICT(key) DO UPDATE SET
                    value = excluded.value,
                    updated_at = datetime('now')
                """,
                (key, value),
            )
            conn.commit()

    def save_hardware_scan(self, snapshot: dict[str, Any]) -> None:
        self.set_value("last_hardware_scan", json.dumps(snapshot))
        self.set_value("last_hardware_scan_time", str(snapshot.get("scanned_at") or ""))

    def load_hardware_scan(self) -> dict[str, Any] | None:
        raw = self.get_value("last_hardware_scan", "")
        if not raw:
            return None
        try:
            obj = json.loads(raw)
            return obj if isinstance(obj, dict) else None
        except json.JSONDecodeError:
            return None

    def get_gpu_selection(self) -> dict[str, Any]:
        mode = self.get_value("gpu_selection_mode", "auto")
        if mode not in {"auto", "manual", "cpu_only"}:
            mode = "auto"
        preferred = self.get_value("preferred_gpu_id", "") or None
        return {
            "mode": mode,
            "preferred_gpu_id": preferred,
        }

    def set_gpu_selection(self, mode: str, preferred_gpu_id: str | None) -> dict[str, Any]:
        if mode not in {"auto", "manual", "cpu_only"}:
            raise ValueError("mode must be one of: auto, manual, cpu_only")
        self.set_value("gpu_selection_mode", mode)
        self.set_value("preferred_gpu_id", preferred_gpu_id or "")
        return self.get_gpu_selection()
