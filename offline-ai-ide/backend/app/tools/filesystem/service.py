"""Workspace-scoped filesystem operations with atomic writes and conflict checks."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import string
import tempfile
from pathlib import Path
from typing import Any

from app.db.database import Database
from app.tools.filesystem.encoding import BinaryFileError, decode_file_bytes, encode_file_text
from app.tools.filesystem.security import (
    IGNORED_DIR_NAMES,
    WorkspaceSecurityError,
    is_ignored_dir,
    resolve_workspace_path,
    validate_workspace_root,
)

ACTIVE_WORKSPACE_KEY = "active_workspace"
RECENT_WORKSPACES_KEY = "recent_workspaces"

MAX_READ_BYTES = 2 * 1024 * 1024  # 2 MB
MAX_SEARCH_FILE_BYTES = 1 * 1024 * 1024  # 1 MB


class FileConflictError(RuntimeError):
    """Raised when a file already exists or was modified externally on disk."""

    def __init__(self, message: str, *, disk_mtime_ns: int | None = None, disk_sha256: str | None = None) -> None:
        super().__init__(message)
        self.disk_mtime_ns = disk_mtime_ns
        self.disk_sha256 = disk_sha256


class ConfirmationRequiredError(ValueError):
    """Raised when a destructive filesystem action lacks explicit confirmation."""


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


class FilesystemWorkspaceService:
    """Real filesystem integration scoped strictly to the selected workspace root."""

    def __init__(
        self,
        database: Database,
        *,
        backup_manager: Any | None = None,
        policy_manager: Any | None = None,
        audit_logger: Any | None = None,
    ) -> None:
        self._db = database
        self._backups = backup_manager
        self._policy = policy_manager
        self._audit = audit_logger

    def _max_file_bytes(self) -> int:
        if self._policy is not None:
            try:
                mb = int(self._policy.get_policy().get("max_file_size_mb", 2))
                return max(1, min(20, mb)) * 1024 * 1024
            except Exception:
                pass
        return MAX_READ_BYTES

    def _maybe_backup(self, root: Path, norm_rel: str, reason: str) -> None:
        if self._backups is None:
            return
        enabled = True
        retention = 50
        if self._policy is not None:
            try:
                pol = self._policy.get_policy()
                enabled = bool(pol.get("auto_backup_enabled", True))
                retention = int(pol.get("backup_retention_count", 50))
            except Exception:
                pass
        if not enabled:
            return
        rec = self._backups.backup_entry(root, norm_rel, reason=reason, retention_count=retention)
        if rec and self._audit is not None:
            self._audit.record(
                "backup_created",
                severity="info",
                message=f"Automatic backup created before {reason}: {norm_rel}",
                actor="filesystem",
                target=norm_rel,
                metadata={"backup_id": rec["id"], "size_bytes": rec["size_bytes"]},
            )

    def get_active_workspace_root(self) -> Path | None:
        stored = self._db.get_setting(ACTIVE_WORKSPACE_KEY)
        if not isinstance(stored, str) or not stored.strip():
            return None
        try:
            return validate_workspace_root(stored)
        except (WorkspaceSecurityError, FileNotFoundError, NotADirectoryError):
            return None

    def _require_root(self) -> Path:
        root = self.get_active_workspace_root()
        if root is None:
            raise FileNotFoundError("No active workspace directory is open.")
        return root

    def get_recent_workspaces(self) -> list[str]:
        raw = self._db.get_setting(RECENT_WORKSPACES_KEY, [])
        if not isinstance(raw, list):
            return []
        return [str(item) for item in raw if isinstance(item, str)]

    def get_workspace_info(self) -> dict[str, Any]:
        root = self.get_active_workspace_root()
        return {
            "open": root is not None,
            "name": root.name if root else None,
            "root_path": str(root) if root else None,
            "recent_workspaces": self.get_recent_workspaces(),
            "ignored_directories": sorted(IGNORED_DIR_NAMES),
        }

    def open_workspace(self, raw_path: str) -> dict[str, Any]:
        root = validate_workspace_root(raw_path)
        root_str = str(root)
        self._db.set_setting(ACTIVE_WORKSPACE_KEY, root_str)

        recents = [p for p in self.get_recent_workspaces() if p != root_str]
        recents.insert(0, root_str)
        self._db.set_setting(RECENT_WORKSPACES_KEY, recents[:12])
        return self.get_workspace_info()

    def browse_directories(self, raw_path: str | None = None) -> dict[str, Any]:
        """List accessible child directories so users can pick a real folder in the UI."""
        if not raw_path or not raw_path.strip():
            active = self.get_active_workspace_root()
            target = active if active else Path.cwd()
        else:
            target = validate_workspace_root(raw_path)

        dirs: list[dict[str, str]] = []
        try:
            with os.scandir(target) as it:
                for entry in it:
                    try:
                        if not entry.is_dir(follow_symlinks=False):
                            continue
                        if is_ignored_dir(entry.name):
                            continue
                        dirs.append({"name": entry.name, "path": str(Path(entry.path).resolve())})
                    except OSError:
                        continue
        except PermissionError:
            pass

        dirs.sort(key=lambda d: d["name"].lower())
        parent = str(target.parent) if target.parent != target else None

        roots: list[str] = []
        if os.name == "nt":
            for letter in string.ascii_uppercase:
                drive = f"{letter}:\\"
                if os.path.exists(drive):
                    roots.append(drive)
        else:
            roots.append("/")

        return {
            "current": str(target),
            "parent": parent,
            "roots": roots,
            "directories": dirs,
        }

    def get_tree(self, relative_path: str = "", max_entries: int = 5000) -> dict[str, Any]:
        root = self._require_root()
        target, norm_rel = resolve_workspace_path(root, relative_path, allow_root=True)
        if not target.is_dir():
            raise NotADirectoryError(f"Not a directory: {norm_rel or '/'}")

        counter = {"count": 0, "truncated": False}

        def walk(dir_path: Path, rel_prefix: str) -> list[dict[str, Any]]:
            nodes: list[dict[str, Any]] = []
            try:
                entries = list(os.scandir(dir_path))
            except PermissionError:
                return nodes

            entries.sort(key=lambda e: (not e.is_dir(follow_symlinks=False), e.name.lower()))

            for entry in entries:
                if counter["count"] >= max_entries:
                    counter["truncated"] = True
                    break

                name = entry.name
                entry_rel = f"{rel_prefix}/{name}" if rel_prefix else name

                try:
                    is_symlink = entry.is_symlink()
                    if is_symlink:
                        # Skip symlinks that point outside the workspace root.
                        try:
                            Path(entry.path).resolve(strict=True).relative_to(root)
                        except (ValueError, OSError):
                            continue

                    if entry.is_dir(follow_symlinks=False):
                        if is_ignored_dir(name):
                            continue
                        counter["count"] += 1
                        children = walk(Path(entry.path), entry_rel)
                        nodes.append(
                            {
                                "name": name,
                                "path": entry_rel,
                                "type": "folder",
                                "children": children,
                            }
                        )
                    elif entry.is_file(follow_symlinks=False):
                        st = entry.stat(follow_symlinks=False)
                        counter["count"] += 1
                        nodes.append(
                            {
                                "name": name,
                                "path": entry_rel,
                                "type": "file",
                                "size_bytes": st.st_size,
                                "mtime_ns": st.st_mtime_ns,
                            }
                        )
                except OSError:
                    continue
            return nodes

        return {
            "root_path": str(root),
            "name": root.name,
            "base": norm_rel,
            "tree": walk(target, norm_rel),
            "entry_count": counter["count"],
            "truncated": counter["truncated"],
            "ignored_directories": sorted(IGNORED_DIR_NAMES),
        }

    def read_file(self, relative_path: str) -> dict[str, Any]:
        root = self._require_root()
        target, norm_rel = resolve_workspace_path(root, relative_path)
        if not target.exists():
            raise FileNotFoundError(f"File not found: {norm_rel}")
        if not target.is_file():
            raise IsADirectoryError(f"Path is a directory: {norm_rel}")

        st = target.stat()
        max_bytes = self._max_file_bytes()
        if st.st_size > max_bytes:
            raise ValueError(
                f"File exceeds maximum editable size ({max_bytes // (1024 * 1024)} MB): {norm_rel}"
            )

        raw = target.read_bytes()
        text, encoding = decode_file_bytes(raw)
        return {
            "path": norm_rel,
            "content": text,
            "encoding": encoding,
            "size_bytes": len(raw),
            "mtime_ns": st.st_mtime_ns,
            "sha256": _sha256(raw),
            "readonly": not os.access(target, os.W_OK),
        }

    def write_file(
        self,
        relative_path: str,
        content: str,
        *,
        encoding: str = "utf-8",
        expected_mtime_ns: int | None = None,
        force: bool = False,
    ) -> dict[str, Any]:
        root = self._require_root()
        target, norm_rel = resolve_workspace_path(root, relative_path)
        if target.exists() and target.is_dir():
            raise IsADirectoryError(f"Cannot overwrite directory: {norm_rel}")

        if target.exists() and expected_mtime_ns is not None and not force:
            current_st = target.stat()
            if current_st.st_mtime_ns != expected_mtime_ns:
                disk_sha = _sha256(target.read_bytes()) if current_st.st_size <= self._max_file_bytes() else None
                raise FileConflictError(
                    f"'{norm_rel}' was modified externally on disk.",
                    disk_mtime_ns=current_st.st_mtime_ns,
                    disk_sha256=disk_sha,
                )

        target.parent.mkdir(parents=True, exist_ok=True)
        raw = encode_file_text(content, encoding=encoding)
        if len(raw) > self._max_file_bytes():
            raise ValueError(
                f"Content exceeds maximum writable file size ({self._max_file_bytes() // (1024 * 1024)} MB)."
            )
        if target.exists() and target.is_file():
            try:
                if target.read_bytes() != raw:
                    self._maybe_backup(root, norm_rel, "overwrite")
            except OSError:
                pass

        # Atomic replace within the same directory to prevent corrupted writes.
        fd, tmp_name = tempfile.mkstemp(prefix=".offline-ide-", dir=str(target.parent))
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(raw)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_name, target)
        except Exception:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise

        st = target.stat()
        return {
            "path": norm_rel,
            "encoding": encoding,
            "size_bytes": len(raw),
            "mtime_ns": st.st_mtime_ns,
            "sha256": _sha256(raw),
        }

    def stat_files(self, paths: list[str]) -> dict[str, dict[str, Any]]:
        root = self._require_root()
        results: dict[str, dict[str, Any]] = {}
        for rel in paths[:200]:
            try:
                target, norm_rel = resolve_workspace_path(root, rel)
            except WorkspaceSecurityError:
                results[rel] = {"exists": False, "error": "invalid_path"}
                continue
            if not target.exists():
                results[norm_rel] = {"exists": False}
                continue
            st = target.stat()
            results[norm_rel] = {
                "exists": True,
                "is_file": target.is_file(),
                "size_bytes": st.st_size,
                "mtime_ns": st.st_mtime_ns,
            }
        return results

    def create_file(self, relative_path: str, content: str = "", encoding: str = "utf-8") -> dict[str, Any]:
        root = self._require_root()
        target, norm_rel = resolve_workspace_path(root, relative_path)
        if target.exists():
            raise FileConflictError(f"Entry already exists: {norm_rel}")
        return self.write_file(norm_rel, content, encoding=encoding, force=True)

    def create_folder(self, relative_path: str) -> dict[str, Any]:
        root = self._require_root()
        target, norm_rel = resolve_workspace_path(root, relative_path)
        if target.exists():
            raise FileConflictError(f"Entry already exists: {norm_rel}")
        target.mkdir(parents=True, exist_ok=False)
        return {"path": norm_rel, "type": "folder"}

    def rename_entry(self, old_path: str, new_path: str) -> dict[str, Any]:
        root = self._require_root()
        src, norm_src = resolve_workspace_path(root, old_path)
        dst, norm_dst = resolve_workspace_path(root, new_path)

        if not src.exists():
            raise FileNotFoundError(f"Entry not found: {norm_src}")
        if norm_src == norm_dst:
            return {"old_path": norm_src, "new_path": norm_dst, "type": "folder" if src.is_dir() else "file"}
        if dst.exists():
            raise FileConflictError(f"Target already exists: {norm_dst}")
        if src.is_dir() and norm_dst.startswith(f"{norm_src}/"):
            raise WorkspaceSecurityError("Cannot move a folder inside itself.")

        dst.parent.mkdir(parents=True, exist_ok=True)
        src.rename(dst)
        return {
            "old_path": norm_src,
            "new_path": norm_dst,
            "type": "folder" if dst.is_dir() else "file",
        }

    def delete_entry(self, relative_path: str, *, confirm: bool = False) -> dict[str, Any]:
        if not confirm:
            raise ConfirmationRequiredError(
                "Destructive deletion requires explicit confirmation (confirm=true)."
            )
        root = self._require_root()
        target, norm_rel = resolve_workspace_path(root, relative_path)
        if not target.exists():
            raise FileNotFoundError(f"Entry not found: {norm_rel}")

        if target.is_dir() and not target.is_symlink():
            self._maybe_backup(root, norm_rel, "delete")
            entry_type = "folder"
            shutil.rmtree(target)
        else:
            if target.is_file() and not target.is_symlink():
                self._maybe_backup(root, norm_rel, "delete")
            entry_type = "file"
            target.unlink()
        if self._audit is not None:
            self._audit.record(
                "file_deleted",
                severity="warn",
                message=f"Deleted {entry_type} '{norm_rel}' after confirmation.",
                actor="filesystem",
                target=norm_rel,
            )
        return {"deleted": norm_rel, "type": entry_type}

    def _iter_workspace_files(self, root: Path):
        for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
            dirnames[:] = [d for d in dirnames if not is_ignored_dir(d)]
            dirnames.sort(key=str.lower)
            for fname in sorted(filenames, key=str.lower):
                full = Path(dirpath) / fname
                try:
                    resolved = full.resolve(strict=True)
                    rel = resolved.relative_to(root).as_posix()
                except (ValueError, OSError):
                    continue
                yield resolved, rel

    def search_files(self, query: str, limit: int = 100) -> dict[str, Any]:
        root = self._require_root()
        q = query.strip().lower()
        results: list[dict[str, Any]] = []

        for full, rel in self._iter_workspace_files(root):
            if q and q not in rel.lower():
                continue
            try:
                st = full.stat()
                results.append({"path": rel, "name": full.name, "size_bytes": st.st_size})
            except OSError:
                continue
            if len(results) >= limit:
                break

        return {"query": query, "results": results, "count": len(results)}

    def search_content(
        self,
        query: str,
        *,
        case_sensitive: bool = False,
        whole_word: bool = False,
        regex: bool = False,
        max_results: int = 200,
    ) -> dict[str, Any]:
        root = self._require_root()
        if not query:
            return {"query": query, "groups": [], "total_matches": 0}

        pattern_src = query if regex else re.escape(query)
        if whole_word:
            pattern_src = rf"\b{pattern_src}\b"
        flags = 0 if case_sensitive else re.IGNORECASE
        compiled = re.compile(pattern_src, flags)

        groups: list[dict[str, Any]] = []
        total = 0

        for full, rel in self._iter_workspace_files(root):
            if total >= max_results:
                break
            try:
                st = full.stat()
                if st.st_size > MAX_SEARCH_FILE_BYTES:
                    continue
                raw = full.read_bytes()
                text, _ = decode_file_bytes(raw)
            except (OSError, BinaryFileError):
                continue

            matches: list[dict[str, Any]] = []
            for idx, line in enumerate(text.splitlines(), start=1):
                found = compiled.search(line)
                if found:
                    matches.append(
                        {
                            "line": idx,
                            "column": found.start() + 1,
                            "text": line.strip()[:240] or "(blank line)",
                        }
                    )
                    total += 1
                    if len(matches) >= 30 or total >= max_results:
                        break
            if matches:
                groups.append({"path": rel, "matches": matches})

        return {"query": query, "groups": groups, "total_matches": total}
