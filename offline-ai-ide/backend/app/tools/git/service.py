"""Real Git repository operations and safe automatic checkpoints."""

from __future__ import annotations

import json
import shutil
import subprocess
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.db.database import Database
from app.tools.filesystem.security import WorkspaceSecurityError, resolve_workspace_path

CHECKPOINTS_SETTING_PREFIX = "git_checkpoints:"
MAX_CHECKPOINTS_PER_WS = 20


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _run_git(cwd: Path, args: list[str], timeout: int = 15) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )


class GitError(RuntimeError):
    """Raised when a Git command fails or the directory is not a repository."""


class GitService:
    """Real Git integration scoped strictly to the active workspace."""

    def __init__(self, database: Database, checkpoint_root: Path) -> None:
        self._db = database
        self._checkpoint_root = checkpoint_root
        self._checkpoint_root.mkdir(parents=True, exist_ok=True)

    def _repo_root(self, workspace_root: Path) -> Path | None:
        try:
            res = _run_git(workspace_root, ["rev-parse", "--show-toplevel"])
        except (FileNotFoundError, subprocess.TimeoutExpired):
            return None
        if res.returncode != 0:
            return None
        top = res.stdout.strip()
        return Path(top).resolve() if top else None

    def get_status(self, workspace_root: Path) -> dict[str, Any]:
        repo_root = self._repo_root(workspace_root)
        if repo_root is None:
            return {
                "is_repo": False,
                "branch": None,
                "head": None,
                "staged": [],
                "unstaged": [],
                "untracked": [],
                "clean": True,
                "git_available": shutil.which("git") is not None,
            }

        status_res = _run_git(repo_root, ["status", "--porcelain=v1", "-b"])
        if status_res.returncode != 0:
            raise GitError(status_res.stderr.strip() or "git status failed.")

        head_res = _run_git(repo_root, ["rev-parse", "--short", "HEAD"])
        head_sha = head_res.stdout.strip() if head_res.returncode == 0 else None

        branch = "HEAD"
        staged: list[dict[str, str]] = []
        unstaged: list[dict[str, str]] = []
        untracked: list[dict[str, str]] = []

        for line in status_res.stdout.splitlines():
            if not line:
                continue
            if line.startswith("## "):
                header = line[3:].strip()
                if header.startswith("No commits yet on "):
                    branch = header.replace("No commits yet on ", "").strip()
                else:
                    branch = header.split("...")[0].strip()
                continue

            if len(line) < 3:
                continue
            x, y = line[0], line[1]
            raw_path = line[3:].strip()
            if " -> " in raw_path:
                raw_path = raw_path.split(" -> ", 1)[1].strip()
            rel_path = raw_path.strip('"').replace("\\", "/")

            if x == "?" and y == "?":
                untracked.append({"path": rel_path, "status": "A", "kind": "untracked"})
                continue
            if x != " ":
                staged.append({"path": rel_path, "status": x, "kind": _kind_from_code(x)})
            if y != " ":
                unstaged.append({"path": rel_path, "status": y, "kind": _kind_from_code(y)})

        return {
            "is_repo": True,
            "repo_root": str(repo_root),
            "branch": branch,
            "head": head_sha,
            "staged": staged,
            "unstaged": unstaged,
            "untracked": untracked,
            "clean": not (staged or unstaged or untracked),
            "git_available": True,
        }

    def get_diff(self, workspace_root: Path, path: str | None = None, *, staged: bool = False) -> dict[str, Any]:
        repo_root = self._repo_root(workspace_root)
        if repo_root is None:
            raise GitError("Active workspace is not a Git repository.")

        args = ["diff", "--no-color"]
        if staged:
            args.append("--cached")
        if path:
            target, norm_rel = resolve_workspace_path(repo_root, path)
            args.extend(["--", norm_rel])
            res = _run_git(repo_root, args)
            diff_text = res.stdout
            # If empty and file is untracked, synthesize an added-file unified diff.
            if not diff_text.strip() and not staged and target.is_file():
                try:
                    content = target.read_text(encoding="utf-8", errors="replace")
                    lines = content.splitlines()
                    body = "\n".join(f"+{ln}" for ln in lines)
                    diff_text = f"--- /dev/null\n+++ b/{norm_rel}\n@@ -0,0 +1,{len(lines)} @@\n{body}\n"
                except OSError:
                    pass
            return {"path": norm_rel, "staged": staged, "diff": diff_text}

        res = _run_git(repo_root, args)
        if res.returncode != 0:
            raise GitError(res.stderr.strip() or "git diff failed.")
        return {"path": None, "staged": staged, "diff": res.stdout}

    def stage_files(self, workspace_root: Path, paths: list[str] | None = None, *, stage_all: bool = False) -> dict[str, Any]:
        repo_root = self._repo_root(workspace_root)
        if repo_root is None:
            raise GitError("Active workspace is not a Git repository.")

        if stage_all:
            res = _run_git(repo_root, ["add", "-A"])
        elif paths:
            safe_paths = [resolve_workspace_path(repo_root, p)[1] for p in paths]
            res = _run_git(repo_root, ["add", "--", *safe_paths])
        else:
            raise ValueError("Provide paths or set all=true.")

        if res.returncode != 0:
            raise GitError(res.stderr.strip() or "git add failed.")
        return self.get_status(workspace_root)

    def unstage_files(self, workspace_root: Path, paths: list[str] | None = None, *, unstage_all: bool = False) -> dict[str, Any]:
        repo_root = self._repo_root(workspace_root)
        if repo_root is None:
            raise GitError("Active workspace is not a Git repository.")

        has_head = _run_git(repo_root, ["rev-parse", "--verify", "HEAD"]).returncode == 0
        if unstage_all:
            args = ["reset", "HEAD"] if has_head else ["rm", "-r", "--cached", "--ignore-unmatch", "."]
            res = _run_git(repo_root, args)
        elif paths:
            safe_paths = [resolve_workspace_path(repo_root, p)[1] for p in paths]
            args = ["reset", "HEAD", "--", *safe_paths] if has_head else ["rm", "--cached", "--ignore-unmatch", "--", *safe_paths]
            res = _run_git(repo_root, args)
        else:
            raise ValueError("Provide paths or set all=true.")

        if res.returncode != 0:
            raise GitError(res.stderr.strip() or "git unstage failed.")
        return self.get_status(workspace_root)

    def commit(self, workspace_root: Path, message: str) -> dict[str, Any]:
        repo_root = self._repo_root(workspace_root)
        if repo_root is None:
            raise GitError("Active workspace is not a Git repository.")
        clean_msg = message.strip()
        if not clean_msg:
            raise ValueError("Commit message cannot be empty.")

        res = _run_git(repo_root, ["commit", "-m", clean_msg])
        if res.returncode != 0:
            raise GitError((res.stderr or res.stdout).strip() or "git commit failed.")

        head = _run_git(repo_root, ["rev-parse", "--short", "HEAD"]).stdout.strip()
        return {
            "commit": head,
            "message": clean_msg,
            "output": res.stdout.strip(),
            "status": self.get_status(workspace_root),
        }

    def get_log(self, workspace_root: Path, limit: int = 30) -> list[dict[str, str]]:
        repo_root = self._repo_root(workspace_root)
        if repo_root is None:
            return []

        sep = "\x1f"
        fmt = f"%H{sep}%h{sep}%an{sep}%aI{sep}%s"
        res = _run_git(repo_root, ["log", f"-n{max(1, min(100, limit))}", f"--pretty=format:{fmt}"])
        if res.returncode != 0:
            return []

        commits: list[dict[str, str]] = []
        for line in res.stdout.splitlines():
            parts = line.split(sep)
            if len(parts) < 5:
                continue
            commits.append(
                {
                    "hash": parts[0],
                    "short_hash": parts[1],
                    "author": parts[2],
                    "date": parts[3],
                    "subject": parts[4],
                }
            )
        return commits

    def revert_file(self, workspace_root: Path, path: str, *, confirm: bool = False) -> dict[str, Any]:
        if not confirm:
            raise ValueError("Reverting changes requires explicit confirmation (confirm=true).")
        repo_root = self._repo_root(workspace_root)
        if repo_root is None:
            raise GitError("Active workspace is not a Git repository.")

        target, norm_rel = resolve_workspace_path(repo_root, path)
        tracked = _run_git(repo_root, ["ls-files", "--error-unmatch", "--", norm_rel]).returncode == 0
        if tracked:
            res = _run_git(repo_root, ["checkout", "--", norm_rel])
            if res.returncode != 0:
                raise GitError(res.stderr.strip() or f"Failed to revert {norm_rel}.")
            return {"reverted": norm_rel, "action": "restored", "status": self.get_status(workspace_root)}

        if target.exists():
            if target.is_dir():
                shutil.rmtree(target)
            else:
                target.unlink()
            return {"reverted": norm_rel, "action": "removed_untracked", "status": self.get_status(workspace_root)}

        raise FileNotFoundError(f"Path not found in repository: {norm_rel}")

    def _checkpoints_key(self, workspace_root: Path) -> str:
        return f"{CHECKPOINTS_SETTING_PREFIX}{str(workspace_root.resolve())}"

    def list_checkpoints(self, workspace_root: Path) -> list[dict[str, Any]]:
        raw = self._db.get_setting(self._checkpoints_key(workspace_root), [])
        return list(raw) if isinstance(raw, list) else []

    def create_checkpoint(self, workspace_root: Path, label: str = "manual") -> dict[str, Any]:
        root = workspace_root.resolve()
        cp_id = f"cp-{uuid.uuid4().hex[:8]}"
        now = _now_iso()
        repo_root = self._repo_root(root)

        # Prefer a real non-destructive Git stash ref when repo has HEAD; otherwise copy snapshot.
        entry: dict[str, Any]
        if repo_root is not None and _run_git(repo_root, ["rev-parse", "--verify", "HEAD"]).returncode == 0:
            stash_res = _run_git(repo_root, ["stash", "create", f"offline-ide:{label}"])
            commit_sha = stash_res.stdout.strip()
            if commit_sha:
                ref_name = f"refs/offline-ide/checkpoints/{cp_id}"
                _run_git(repo_root, ["update-ref", ref_name, commit_sha])
                entry = {
                    "id": cp_id,
                    "label": label,
                    "kind": "git_ref",
                    "ref": ref_name,
                    "commit": commit_sha[:10],
                    "created_at": now,
                }
            else:
                head_sha = _run_git(repo_root, ["rev-parse", "HEAD"]).stdout.strip()
                entry = {
                    "id": cp_id,
                    "label": label,
                    "kind": "git_head",
                    "commit": head_sha[:10],
                    "created_at": now,
                }
        else:
            snap_dir = self._checkpoint_root / cp_id
            snap_dir.mkdir(parents=True, exist_ok=True)
            copied = 0
            total_bytes = 0
            ignored = {".git", "node_modules", ".venv", "venv", "dist", "build", "__pycache__", ".pytest_cache"}
            for item in root.rglob("*"):
                rel_parts = item.relative_to(root).parts
                if any(part in ignored for part in rel_parts):
                    continue
                if item.is_symlink() or not item.is_file():
                    continue
                try:
                    st = item.stat()
                except OSError:
                    continue
                if st.st_size > 2_000_000 or total_bytes + st.st_size > 25_000_000 or copied >= 300:
                    continue
                dest = snap_dir.joinpath(*rel_parts)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(item, dest)
                total_bytes += st.st_size
                copied += 1
            entry = {
                "id": cp_id,
                "label": label,
                "kind": "file_snapshot",
                "snapshot_dir": str(snap_dir),
                "file_count": copied,
                "created_at": now,
            }

        items = [entry, *self.list_checkpoints(root)]
        self._db.set_setting(self._checkpoints_key(root), items[:MAX_CHECKPOINTS_PER_WS])
        return entry

    def restore_checkpoint(self, workspace_root: Path, checkpoint_id: str, *, confirm: bool = False) -> dict[str, Any]:
        if not confirm:
            raise ValueError("Restoring a checkpoint requires explicit confirmation (confirm=true).")
        root = workspace_root.resolve()
        items = self.list_checkpoints(root)
        target = next((c for c in items if c.get("id") == checkpoint_id), None)
        if target is None:
            raise KeyError(f"Checkpoint not found: {checkpoint_id}")

        kind = target.get("kind")
        if kind in {"git_ref", "git_head"}:
            repo_root = self._repo_root(root)
            if repo_root is None:
                raise GitError("Workspace is no longer a Git repository.")
            ref = target.get("ref") or target.get("commit")
            res = _run_git(repo_root, ["restore", "--source", str(ref), "--staged", "--worktree", "."])
            if res.returncode != 0:
                res = _run_git(repo_root, ["checkout", str(ref), "--", "."])
                if res.returncode != 0:
                    raise GitError(res.stderr.strip() or "Failed to restore Git checkpoint.")
            return {"restored": checkpoint_id, "kind": kind, "status": self.get_status(root)}

        snap_dir = Path(str(target.get("snapshot_dir") or "")).resolve()
        try:
            snap_dir.relative_to(self._checkpoint_root.resolve())
        except ValueError as exc:
            raise WorkspaceSecurityError("Checkpoint snapshot path escapes checkpoint root.") from exc
        if not snap_dir.is_dir():
            raise FileNotFoundError("Checkpoint snapshot directory is missing.")
        restored_files = 0
        for item in snap_dir.rglob("*"):
            if item.is_symlink() or not item.is_file():
                continue
            rel = item.relative_to(snap_dir).as_posix()
            dest, _ = resolve_workspace_path(root, rel)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, dest)
            restored_files += 1
        return {"restored": checkpoint_id, "kind": kind, "files": restored_files}


def _kind_from_code(code: str) -> str:
    if code == "A":
        return "added"
    if code == "D":
        return "deleted"
    if code == "R":
        return "renamed"
    return "modified"
