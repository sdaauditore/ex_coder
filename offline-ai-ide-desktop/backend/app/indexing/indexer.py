"""Incremental offline project indexer backed by SQLite and Tree-sitter."""

from __future__ import annotations

import hashlib
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.db.database import Database
from app.indexing.detector import (
    detect_frameworks,
    detect_language,
    is_config_file,
    is_dependency_file,
)
from app.indexing.memory import ProjectMemoryStore
from app.indexing.search import detect_ripgrep
from app.indexing.symbols import extract_symbols, get_tree_sitter_status
from app.tools.filesystem.encoding import BinaryFileError, decode_file_bytes
from app.tools.filesystem.security import is_ignored_dir

MAX_INDEX_FILE_BYTES = 1 * 1024 * 1024  # 1 MB


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _root_key(workspace_root: Path | str) -> str:
    return str(Path(workspace_root).resolve())


class ProjectIndexer:
    """Scans a workspace, extracts symbols, detects stack metadata, and updates incrementally."""

    def __init__(self, database: Database, memory_store: ProjectMemoryStore) -> None:
        self._db = database
        self._memory = memory_store

    def index_workspace(self, workspace_root: Path | str, *, incremental: bool = True) -> dict[str, Any]:
        started = time.perf_counter()
        root = Path(workspace_root).resolve()
        if not root.is_dir():
            raise FileNotFoundError(f"Workspace directory not found: {root}")
        key = _root_key(root)
        now = _now_iso()

        existing_files: dict[str, dict[str, Any]] = {}
        if incremental:
            with self._db.connect() as conn:
                rows = conn.execute(
                    "SELECT path, mtime_ns, sha256, language, is_dependency, is_config FROM indexed_files WHERE workspace_root = ?",
                    (key,),
                ).fetchall()
            for row in rows:
                existing_files[str(row["path"])] = dict(row)

        seen_paths: set[str] = set()
        files_scanned = 0
        files_indexed = 0
        files_skipped = 0
        parsers_used: set[str] = set()

        dep_files: list[str] = []
        config_files: list[str] = []
        lang_counts: dict[str, int] = {}

        with self._db.connect() as conn:
            with conn:
                if not incremental:
                    conn.execute("DELETE FROM indexed_symbols WHERE workspace_root = ?", (key,))
                    conn.execute("DELETE FROM indexed_files WHERE workspace_root = ?", (key,))

                for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
                    dirnames[:] = [d for d in dirnames if not is_ignored_dir(d)]
                    dirnames.sort(key=str.lower)

                    for fname in sorted(filenames, key=str.lower):
                        full = Path(dirpath) / fname
                        try:
                            resolved = full.resolve(strict=True)
                            rel = resolved.relative_to(root).as_posix()
                            st = resolved.stat()
                        except (ValueError, OSError):
                            continue

                        files_scanned += 1
                        seen_paths.add(rel)

                        lang = detect_language(rel)
                        lang_counts[lang] = lang_counts.get(lang, 0) + 1
                        is_dep = is_dependency_file(fname)
                        is_cfg = is_config_file(fname)
                        if is_dep:
                            dep_files.append(rel)
                        if is_cfg:
                            config_files.append(rel)

                        prev = existing_files.get(rel)
                        if incremental and prev and int(prev["mtime_ns"]) == st.st_mtime_ns:
                            files_skipped += 1
                            continue

                        if st.st_size > MAX_INDEX_FILE_BYTES:
                            files_skipped += 1
                            continue

                        try:
                            raw = resolved.read_bytes()
                            text, _ = decode_file_bytes(raw)
                        except (OSError, BinaryFileError):
                            files_skipped += 1
                            continue

                        sha = hashlib.sha256(raw).hexdigest()
                        if incremental and prev and str(prev["sha256"]) == sha:
                            conn.execute(
                                "UPDATE indexed_files SET mtime_ns = ?, indexed_at = ? WHERE workspace_root = ? AND path = ?",
                                (st.st_mtime_ns, now, key, rel),
                            )
                            files_skipped += 1
                            continue

                        line_count = text.count("\n") + (1 if text else 0)
                        conn.execute(
                            """
                            INSERT INTO indexed_files
                                (workspace_root, path, language, size_bytes, mtime_ns, sha256, line_count, is_dependency, is_config, indexed_at)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            ON CONFLICT(workspace_root, path) DO UPDATE SET
                                language = excluded.language,
                                size_bytes = excluded.size_bytes,
                                mtime_ns = excluded.mtime_ns,
                                sha256 = excluded.sha256,
                                line_count = excluded.line_count,
                                is_dependency = excluded.is_dependency,
                                is_config = excluded.is_config,
                                indexed_at = excluded.indexed_at
                            """,
                            (key, rel, lang, len(raw), st.st_mtime_ns, sha, line_count, int(is_dep), int(is_cfg), now),
                        )

                        conn.execute(
                            "DELETE FROM indexed_symbols WHERE workspace_root = ? AND path = ?",
                            (key, rel),
                        )
                        symbols = extract_symbols(rel, lang, text)
                        for sym in symbols:
                            parsers_used.add(sym.parser)
                            conn.execute(
                                """
                                INSERT INTO indexed_symbols
                                    (workspace_root, path, name, kind, line, end_line, signature, parent_name, parser)
                                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                                """,
                                (
                                    key,
                                    rel,
                                    sym.name,
                                    sym.kind,
                                    sym.line,
                                    sym.end_line,
                                    sym.signature,
                                    sym.parent_name,
                                    sym.parser,
                                ),
                            )
                        files_indexed += 1

                # Remove deleted files & their symbols incrementally.
                removed_paths = set(existing_files.keys()) - seen_paths
                for rp in removed_paths:
                    conn.execute("DELETE FROM indexed_files WHERE workspace_root = ? AND path = ?", (key, rp))
                    conn.execute("DELETE FROM indexed_symbols WHERE workspace_root = ? AND path = ?", (key, rp))

                total_files = conn.execute(
                    "SELECT COUNT(*) AS c FROM indexed_files WHERE workspace_root = ?", (key,)
                ).fetchone()["c"]
                total_symbols = conn.execute(
                    "SELECT COUNT(*) AS c FROM indexed_symbols WHERE workspace_root = ?", (key,)
                ).fetchone()["c"]

                frameworks = detect_frameworks(root, dep_files, config_files)
                sorted_langs = dict(sorted(lang_counts.items(), key=lambda kv: (-kv[1], kv[0])))

                conn.execute(
                    """
                    INSERT INTO indexed_projects
                        (workspace_root, name, last_indexed_at, file_count, symbol_count, languages_json, frameworks_json, dependency_files_json, config_files_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(workspace_root) DO UPDATE SET
                        name = excluded.name,
                        last_indexed_at = excluded.last_indexed_at,
                        file_count = excluded.file_count,
                        symbol_count = excluded.symbol_count,
                        languages_json = excluded.languages_json,
                        frameworks_json = excluded.frameworks_json,
                        dependency_files_json = excluded.dependency_files_json,
                        config_files_json = excluded.config_files_json
                    """,
                    (
                        key,
                        root.name,
                        now,
                        int(total_files),
                        int(total_symbols),
                        json.dumps(sorted_langs),
                        json.dumps(frameworks),
                        json.dumps(sorted(dep_files)),
                        json.dumps(sorted(config_files)),
                    ),
                )

        # Keep an auto-generated architecture summary entry in persistent project memory.
        top_langs = ", ".join(f"{k} ({v})" for k, v in list(sorted_langs.items())[:6]) or "none"
        fw_text = ", ".join(frameworks) if frameworks else "none detected"
        arch_text = (
            f"Files: {total_files}, Symbols: {total_symbols}. "
            f"Languages: {top_langs}. Frameworks: {fw_text}."
        )
        self._memory.upsert_by_source(
            root,
            category="architecture",
            title="Detected Project Stack",
            content=arch_text,
            source="indexer",
        )

        duration_ms = int((time.perf_counter() - started) * 1000)
        return {
            "workspace_root": key,
            "name": root.name,
            "incremental": incremental,
            "files_scanned": files_scanned,
            "files_indexed": files_indexed,
            "files_skipped_unchanged": files_skipped,
            "files_removed": len(removed_paths),
            "total_files": int(total_files),
            "total_symbols": int(total_symbols),
            "languages": sorted_langs,
            "frameworks": frameworks,
            "dependency_files": sorted(dep_files),
            "config_files": sorted(config_files),
            "parsers_used": sorted(parsers_used),
            "duration_ms": duration_ms,
            "last_indexed_at": now,
        }

    def get_summary(self, workspace_root: Path | str) -> dict[str, Any]:
        key = _root_key(workspace_root)
        with self._db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM indexed_projects WHERE workspace_root = ?",
                (key,),
            ).fetchone()

        engines = {
            "tree_sitter": get_tree_sitter_status(),
            "ripgrep": {"available": detect_ripgrep() is not None, "path": detect_ripgrep()},
        }
        if row is None:
            return {
                "indexed": False,
                "workspace_root": key,
                "file_count": 0,
                "symbol_count": 0,
                "languages": {},
                "frameworks": [],
                "dependency_files": [],
                "config_files": [],
                "last_indexed_at": None,
                "engines": engines,
            }

        return {
            "indexed": True,
            "workspace_root": key,
            "name": row["name"],
            "file_count": int(row["file_count"]),
            "symbol_count": int(row["symbol_count"]),
            "languages": json.loads(row["languages_json"] or "{}"),
            "frameworks": json.loads(row["frameworks_json"] or "[]"),
            "dependency_files": json.loads(row["dependency_files_json"] or "[]"),
            "config_files": json.loads(row["config_files_json"] or "[]"),
            "last_indexed_at": row["last_indexed_at"],
            "engines": engines,
        }

    def search_index(
        self,
        workspace_root: Path | str,
        query: str,
        *,
        kind: str | None = None,
        limit: int = 50,
    ) -> dict[str, Any]:
        key = _root_key(workspace_root)
        q = query.strip()
        like = f"%{q}%"

        with self._db.connect() as conn:
            sym_sql = "SELECT path, name, kind, line, end_line, signature, parent_name, parser FROM indexed_symbols WHERE workspace_root = ?"
            sym_params: list[Any] = [key]
            if q:
                sym_sql += " AND (name LIKE ? OR path LIKE ? OR signature LIKE ?)"
                sym_params.extend([like, like, like])
            if kind:
                sym_sql += " AND kind = ?"
                sym_params.append(kind)
            sym_sql += " ORDER BY name ASC, path ASC LIMIT ?"
            sym_params.append(limit)
            sym_rows = conn.execute(sym_sql, sym_params).fetchall()

            file_sql = "SELECT path, language, line_count, size_bytes, is_dependency, is_config FROM indexed_files WHERE workspace_root = ?"
            file_params: list[Any] = [key]
            if q:
                file_sql += " AND path LIKE ?"
                file_params.append(like)
            file_sql += " ORDER BY path ASC LIMIT ?"
            file_params.append(limit)
            file_rows = conn.execute(file_sql, file_params).fetchall()

        return {
            "query": query,
            "symbols": [dict(r) for r in sym_rows],
            "files": [dict(r) for r in file_rows],
        }
