"""Automatic workspace-external file backups before destructive edits or deletes."""

from __future__ import annotations

import hashlib
import shutil
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.db.database import Database
from app.tools.filesystem.security import resolve_workspace_path

BACKUPS_KEY_PREFIX = "security.backups:"
MAX_BACKUP_FILE_BYTES = 5 * 1024 * 1024  # 5 MB safety cap


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _ws_hash(workspace_root: Path) -> str:
    return hashlib.sha256(str(workspace_root.resolve()).encode("utf-8")).hexdigest()[:16]


class BackupManager:
    """Stores timestamped backups outside the workspace and supports safe restore."""

    def __init__(self, database: Database, backup_root: Path) -> None:
        self._db = database
        self._backup_root = backup_root
        self._backup_root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def _setting_key(self, workspace_root: Path) -> str:
        return f"{BACKUPS_KEY_PREFIX}{_ws_hash(workspace_root)}"

    def list_backups(self, workspace_root: Path, *, limit: int = 50) -> list[dict[str, Any]]:
        raw = self._db.get_setting(self._setting_key(workspace_root), default=[])
        items = list(raw) if isinstance(raw, list) else []
        return items[: max(1, min(200, limit))]

    def backup_entry(
        self,
        workspace_root: Path,
        relative_path: str,
        *,
        reason: str = "overwrite",
        retention_count: int = 50,
    ) -> dict[str, Any] | None:
        """Create a real copy of a file or folder before modifying/deleting it."""
        root = workspace_root.resolve()
        target, norm_rel = resolve_workspace_path(root, relative_path)
        if not target.exists() or target.is_symlink():
            return None

        backup_id = f"bak-{uuid.uuid4().hex[:10]}"
        ws_dir = self._backup_root / _ws_hash(root) / backup_id
        ws_dir.mkdir(parents=True, exist_ok=True)

        size_bytes = 0
        entry_type = "file"
        stored_path = ws_dir / "payload"
        try:
            if target.is_file():
                st = target.stat()
                if st.st_size > MAX_BACKUP_FILE_BYTES:
                    shutil.rmtree(ws_dir, ignore_errors=True)
                    return None
                shutil.copy2(target, stored_path)
                size_bytes = st.st_size
                entry_type = "file"
            elif target.is_dir():
                entry_type = "folder"
                shutil.copytree(target, stored_path, symlinks=False, ignore=shutil.ignore_patterns(".git", "node_modules", "__pycache__", ".venv", "venv"))
                for item in stored_path.rglob("*"):
                    if item.is_file():
                        size_bytes += item.stat().st_size
                        if size_bytes > MAX_BACKUP_FILE_BYTES * 4:
                            shutil.rmtree(ws_dir, ignore_errors=True)
                            return None
            else:
                shutil.rmtree(ws_dir, ignore_errors=True)
                return None
        except OSError:
            shutil.rmtree(ws_dir, ignore_errors=True)
            return None

        record: dict[str, Any] = {
            "id": backup_id,
            "workspace_root": str(root),
            "path": norm_rel,
            "type": entry_type,
            "reason": reason,
            "size_bytes": size_bytes,
            "stored_path": str(stored_path),
            "backup_dir": str(ws_dir),
            "created_at": _now_iso(),
        }

        with self._lock:
            items = self.list_backups(root, limit=200)
            items.insert(0, record)
            kept = items[: max(5, min(200, retention_count))]
            pruned = items[max(5, min(200, retention_count)) :]
            self._db.set_setting(self._setting_key(root), kept)

        for old in pruned:
            old_dir = Path(str(old.get("backup_dir") or ""))
            try:
                old_dir.resolve().relative_to(self._backup_root.resolve())
                if old_dir.is_dir():
                    shutil.rmtree(old_dir, ignore_errors=True)
            except (ValueError, OSError):
                continue

        return record

    def restore_backup(
        self,
        workspace_root: Path,
        backup_id: str,
        *,
        confirm: bool = False,
    ) -> dict[str, Any]:
        if not confirm:
            raise ValueError("Restoring a backup requires explicit confirmation (confirm=true).")
        root = workspace_root.resolve()
        items = self.list_backups(root, limit=200)
        entry = next((b for b in items if b.get("id") == backup_id), None)
        if entry is None:
            raise KeyError(f"Backup '{backup_id}' not found.")

        rel_path = str(entry["path"])
        target, norm_rel = resolve_workspace_path(root, rel_path)
        stored = Path(str(entry["stored_path"])).resolve()
        # Ensure stored backup actually lives inside backup_root
        stored.relative_to(self._backup_root.resolve())
        if not stored.exists():
            raise FileNotFoundError(f"Backup payload missing for '{backup_id}'.")

        target.parent.mkdir(parents=True, exist_ok=True)
        if entry["type"] == "file":
            shutil.copy2(stored, target)
        else:
            if target.exists():
                shutil.rmtree(target)
            shutil.copytree(stored, target, symlinks=False)

        return {
            "restored": backup_id,
            "path": norm_rel,
            "type": entry["type"],
        }
