"""SQLite database management for Offline AI IDE."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.db.schema import SCHEMA_VERSION, apply_schema


class Database:
    """Lightweight SQLite wrapper managing initialization, settings, and health checks."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        """Open a configured SQLite connection and close it when done."""
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA busy_timeout = 5000;")
            conn.execute("PRAGMA journal_mode = WAL;")
            conn.execute("PRAGMA foreign_keys = ON;")
            yield conn
        finally:
            conn.close()

    def initialize(self, app_version: str) -> None:
        """Ensure the database file and base schema exist."""
        with self.connect() as conn:
            apply_schema(conn, app_version=app_version)

    def get_setting(self, key: str, default: Any = None) -> Any:
        """Read a JSON-encoded setting value from SQLite."""
        with self.connect() as conn:
            row = conn.execute(
                "SELECT value_json FROM settings WHERE key = ?",
                (key,),
            ).fetchone()
        if row is None:
            return default
        try:
            return json.loads(str(row["value_json"]))
        except json.JSONDecodeError:
            return default

    def set_setting(self, key: str, value: Any) -> None:
        """Upsert a JSON-encoded setting value into SQLite."""
        now = datetime.now(timezone.utc).isoformat()
        encoded = json.dumps(value)
        with self.connect() as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO settings (key, value_json, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(key) DO UPDATE SET
                        value_json = excluded.value_json,
                        updated_at = excluded.updated_at
                    """,
                    (key, encoded, now),
                )

    def delete_setting(self, key: str) -> None:
        """Remove a setting key from SQLite if present."""
        with self.connect() as conn:
            with conn:
                conn.execute("DELETE FROM settings WHERE key = ?", (key,))

    def integrity_check(self) -> dict[str, Any]:
        """Run SQLite PRAGMA integrity_check and return DB health telemetry."""
        try:
            with self.connect() as conn:
                rows = conn.execute("PRAGMA integrity_check;").fetchall()
                results = [str(r[0]) for r in rows]
                ok = results == ["ok"]
                journal_row = conn.execute("PRAGMA journal_mode;").fetchone()
                fk_row = conn.execute("PRAGMA foreign_keys;").fetchone()
                version_row = conn.execute("SELECT sqlite_version() AS version").fetchone()
                schema_row = conn.execute("SELECT MAX(version) AS version FROM schema_migrations").fetchone()
            size_bytes = self.db_path.stat().st_size if self.db_path.exists() else 0
            return {
                "ok": ok,
                "status": "ok" if ok else "corrupt",
                "integrity": results,
                "journal_mode": str(journal_row[0]) if journal_row else "unknown",
                "foreign_keys": bool(fk_row[0]) if fk_row else False,
                "sqlite_version": str(version_row["version"]) if version_row else "unknown",
                "schema_version": int(schema_row["version"]) if schema_row and schema_row["version"] is not None else SCHEMA_VERSION,
                "size_bytes": size_bytes,
                "path": str(self.db_path),
            }
        except sqlite3.Error as exc:
            return {
                "ok": False,
                "status": "error",
                "integrity": [str(exc)],
                "path": str(self.db_path),
            }

    def health_check(self) -> dict[str, Any]:
        """Execute a live query against SQLite and return status metadata."""
        try:
            with self.connect() as conn:
                conn.execute("SELECT 1").fetchone()
                version_row = conn.execute(
                    "SELECT sqlite_version() AS version"
                ).fetchone()
                schema_row = conn.execute(
                    "SELECT MAX(version) AS version FROM schema_migrations"
                ).fetchone()

            return {
                "status": "ok",
                "engine": "sqlite",
                "sqlite_version": str(version_row["version"]) if version_row else "unknown",
                "schema_version": int(schema_row["version"]) if schema_row and schema_row["version"] is not None else SCHEMA_VERSION,
                "path": str(self.db_path),
            }
        except sqlite3.Error as exc:
            return {
                "status": "error",
                "engine": "sqlite",
                "error": str(exc),
                "path": str(self.db_path),
            }
