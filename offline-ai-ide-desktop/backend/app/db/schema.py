"""SQLite schema definitions and initialization migrations."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

SCHEMA_VERSION = 2

SCHEMA_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS schema_migrations (
        version INTEGER PRIMARY KEY,
        applied_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS app_metadata (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS settings (
        key TEXT PRIMARY KEY,
        value_json TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS indexed_projects (
        workspace_root TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        last_indexed_at TEXT NOT NULL,
        file_count INTEGER NOT NULL DEFAULT 0,
        symbol_count INTEGER NOT NULL DEFAULT 0,
        languages_json TEXT NOT NULL DEFAULT '{}',
        frameworks_json TEXT NOT NULL DEFAULT '[]',
        dependency_files_json TEXT NOT NULL DEFAULT '[]',
        config_files_json TEXT NOT NULL DEFAULT '[]'
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS indexed_files (
        workspace_root TEXT NOT NULL,
        path TEXT NOT NULL,
        language TEXT NOT NULL,
        size_bytes INTEGER NOT NULL,
        mtime_ns INTEGER NOT NULL,
        sha256 TEXT NOT NULL,
        line_count INTEGER NOT NULL DEFAULT 0,
        is_dependency INTEGER NOT NULL DEFAULT 0,
        is_config INTEGER NOT NULL DEFAULT 0,
        indexed_at TEXT NOT NULL,
        PRIMARY KEY (workspace_root, path)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS indexed_symbols (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        workspace_root TEXT NOT NULL,
        path TEXT NOT NULL,
        name TEXT NOT NULL,
        kind TEXT NOT NULL,
        line INTEGER NOT NULL,
        end_line INTEGER NOT NULL,
        signature TEXT NOT NULL DEFAULT '',
        parent_name TEXT,
        parser TEXT NOT NULL
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_symbols_root_name
    ON indexed_symbols (workspace_root, name)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_symbols_root_path
    ON indexed_symbols (workspace_root, path)
    """,
    """
    CREATE TABLE IF NOT EXISTS project_memory (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        workspace_root TEXT NOT NULL,
        category TEXT NOT NULL,
        title TEXT NOT NULL,
        content TEXT NOT NULL,
        source TEXT NOT NULL DEFAULT 'user',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_memory_root_cat
    ON project_memory (workspace_root, category)
    """,
)


def apply_schema(conn: sqlite3.Connection, app_version: str) -> None:
    """Create foundation, indexing, and memory tables idempotently."""
    now = datetime.now(timezone.utc).isoformat()
    with conn:
        for statement in SCHEMA_STATEMENTS:
            conn.execute(statement)

        conn.execute(
            """
            INSERT OR IGNORE INTO schema_migrations (version, applied_at)
            VALUES (?, ?)
            """,
            (SCHEMA_VERSION, now),
        )
        conn.execute(
            """
            INSERT INTO app_metadata (key, value, updated_at)
            VALUES ('app_version', ?, ?)
            ON CONFLICT(key) DO UPDATE SET
                value = excluded.value,
                updated_at = excluded.updated_at
            """,
            (app_version, now),
        )
