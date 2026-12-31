"""Persistent SQLite project memory store for architecture, conventions, decisions, and issues."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.db.database import Database

MEMORY_CATEGORIES = (
    "architecture",
    "important_file",
    "user_instruction",
    "convention",
    "decision",
    "completed_task",
    "known_issue",
)

_PRIORITY_CATEGORIES = frozenset({"user_instruction", "convention"})
_WORD_RE = re.compile(r"[A-Za-z0-9_./-]{3,}")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _root_key(workspace_root: Path | str) -> str:
    return str(Path(workspace_root).resolve())


class ProjectMemoryStore:
    """SQLite-backed per-workspace persistent memory with relevance retrieval."""

    def __init__(self, database: Database) -> None:
        self._db = database

    def list_entries(
        self,
        workspace_root: Path | str,
        *,
        category: str | None = None,
        query: str | None = None,
    ) -> list[dict[str, Any]]:
        key = _root_key(workspace_root)
        sql = "SELECT * FROM project_memory WHERE workspace_root = ?"
        params: list[Any] = [key]
        if category and category in MEMORY_CATEGORIES:
            sql += " AND category = ?"
            params.append(category)
        if query and query.strip():
            like = f"%{query.strip()}%"
            sql += " AND (title LIKE ? OR content LIKE ?)"
            params.extend([like, like])
        sql += " ORDER BY updated_at DESC, id DESC"

        with self._db.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]

    def add_entry(
        self,
        workspace_root: Path | str,
        *,
        category: str,
        title: str,
        content: str,
        source: str = "user",
    ) -> dict[str, Any]:
        if category not in MEMORY_CATEGORIES:
            raise ValueError(f"Invalid memory category '{category}'. Use one of: {', '.join(MEMORY_CATEGORIES)}.")
        clean_title = title.strip()
        clean_content = content.strip()
        if not clean_title or not clean_content:
            raise ValueError("Memory title and content cannot be empty.")

        key = _root_key(workspace_root)
        now = _now_iso()
        with self._db.connect() as conn:
            with conn:
                cur = conn.execute(
                    """
                    INSERT INTO project_memory (workspace_root, category, title, content, source, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (key, category, clean_title, clean_content, source, now, now),
                )
                row_id = cur.lastrowid
            row = conn.execute("SELECT * FROM project_memory WHERE id = ?", (row_id,)).fetchone()
        return dict(row) if row else {}

    def upsert_by_source(
        self,
        workspace_root: Path | str,
        *,
        category: str,
        title: str,
        content: str,
        source: str = "indexer",
    ) -> dict[str, Any]:
        """Update an existing auto-generated entry (same category/title/source) without clobbering user entries."""
        key = _root_key(workspace_root)
        now = _now_iso()
        with self._db.connect() as conn:
            existing = conn.execute(
                """
                SELECT id FROM project_memory
                WHERE workspace_root = ? AND category = ? AND title = ? AND source = ?
                """,
                (key, category, title, source),
            ).fetchone()
            with conn:
                if existing:
                    conn.execute(
                        "UPDATE project_memory SET content = ?, updated_at = ? WHERE id = ?",
                        (content, now, existing["id"]),
                    )
                    row_id = existing["id"]
                else:
                    cur = conn.execute(
                        """
                        INSERT INTO project_memory (workspace_root, category, title, content, source, created_at, updated_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (key, category, title, content, source, now, now),
                    )
                    row_id = cur.lastrowid
            row = conn.execute("SELECT * FROM project_memory WHERE id = ?", (row_id,)).fetchone()
        return dict(row) if row else {}

    def update_entry(
        self,
        entry_id: int,
        *,
        title: str | None = None,
        content: str | None = None,
        category: str | None = None,
    ) -> dict[str, Any]:
        with self._db.connect() as conn:
            row = conn.execute("SELECT * FROM project_memory WHERE id = ?", (entry_id,)).fetchone()
            if row is None:
                raise KeyError(f"Memory entry not found: {entry_id}")

            new_cat = category if category is not None else row["category"]
            if new_cat not in MEMORY_CATEGORIES:
                raise ValueError(f"Invalid memory category: '{new_cat}'.")
            new_title = title.strip() if title is not None else row["title"]
            new_content = content.strip() if content is not None else row["content"]
            if not new_title or not new_content:
                raise ValueError("Memory title and content cannot be empty.")

            now = _now_iso()
            with conn:
                conn.execute(
                    """
                    UPDATE project_memory
                    SET category = ?, title = ?, content = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (new_cat, new_title, new_content, now, entry_id),
                )
            updated = conn.execute("SELECT * FROM project_memory WHERE id = ?", (entry_id,)).fetchone()
        return dict(updated) if updated else {}

    def delete_entry(self, entry_id: int) -> bool:
        with self._db.connect() as conn:
            with conn:
                cur = conn.execute("DELETE FROM project_memory WHERE id = ?", (entry_id,))
        return cur.rowcount > 0

    def clear_memory(
        self,
        workspace_root: Path | str,
        *,
        category: str | None = None,
        confirm: bool = False,
    ) -> int:
        if not confirm:
            raise ValueError("Clearing project memory requires explicit confirmation (confirm=true).")
        key = _root_key(workspace_root)
        with self._db.connect() as conn:
            with conn:
                if category and category in MEMORY_CATEGORIES:
                    cur = conn.execute(
                        "DELETE FROM project_memory WHERE workspace_root = ? AND category = ?",
                        (key, category),
                    )
                else:
                    cur = conn.execute("DELETE FROM project_memory WHERE workspace_root = ?", (key,))
        return int(cur.rowcount or 0)

    def retrieve_relevant_context(
        self,
        workspace_root: Path | str,
        query: str,
        *,
        max_chars: int = 3_000,
    ) -> tuple[str, list[dict[str, Any]]]:
        """Select priority and query-relevant memories within a character budget."""
        entries = self.list_entries(workspace_root)
        if not entries:
            return "", []

        terms = {t.lower() for t in _WORD_RE.findall(query)}
        scored: list[tuple[int, dict[str, Any]]] = []
        for entry in entries:
            score = 0
            if entry["category"] in _PRIORITY_CATEGORIES:
                score += 100
            elif entry["category"] == "architecture":
                score += 40
            elif entry["category"] == "known_issue":
                score += 20

            haystack = f"{entry['title']} {entry['content']}".lower()
            for term in terms:
                if term in haystack:
                    score += 10
            if score > 0:
                scored.append((score, entry))

        scored.sort(key=lambda pair: (-pair[0], pair[1]["updated_at"]))

        selected: list[dict[str, Any]] = []
        lines: list[str] = []
        used = 0
        for _, entry in scored:
            block = f"- [{entry['category']}] **{entry['title']}**: {entry['content']}"
            if used + len(block) > max_chars and selected:
                break
            selected.append(entry)
            lines.append(block)
            used += len(block) + 1

        return "\n".join(lines), selected
