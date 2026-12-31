"""Workspace containment and path-traversal security helpers."""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import unquote

IGNORED_DIR_NAMES = frozenset(
    {
        "node_modules",
        ".git",
        "dist",
        "build",
        "__pycache__",
        ".venv",
        "venv",
        "env",
        ".env",
        "virtualenv",
        ".virtualenv",
        "target",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".next",
        ".nuxt",
        ".turbo",
        "site-packages",
    }
)

_WINDOWS_RESERVED_NAMES = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
)

_ENCODED_TRAVERSAL_RE = re.compile(r"%(?:2e|2f|5c|00)", re.IGNORECASE)


class WorkspaceSecurityError(PermissionError):
    """Raised when a path escapes the active workspace or contains invalid tokens."""


def is_ignored_dir(name: str) -> bool:
    """Return True if a directory name should be excluded from trees and search."""
    lower = name.lower()
    return lower in IGNORED_DIR_NAMES or lower.endswith(".egg-info")


def validate_workspace_root(raw_path: str) -> Path:
    """Validate and canonicalize a workspace root directory path."""
    cleaned = raw_path.strip()
    if not cleaned or "\x00" in cleaned:
        raise WorkspaceSecurityError("Invalid workspace directory path.")

    candidate = Path(cleaned).expanduser().resolve()
    if not candidate.exists():
        raise FileNotFoundError(f"Directory does not exist: {candidate}")
    if not candidate.is_dir():
        raise NotADirectoryError(f"Path is not a directory: {candidate}")
    return candidate


def _check_segment_safety(segment: str) -> None:
    # Block Windows Alternate Data Streams (e.g. file.txt:stream)
    if ":" in segment:
        raise WorkspaceSecurityError(f"Invalid path segment containing ':' (ADS blocked): {segment!r}")
    # Block Windows reserved device names (e.g. CON, NUL.txt, COM1)
    stem = segment.split(".", 1)[0].rstrip(" .").upper()
    if stem in _WINDOWS_RESERVED_NAMES:
        raise WorkspaceSecurityError(f"Reserved OS device name is not permitted: {segment!r}")


def resolve_workspace_path(root: Path, relative_path: str, *, allow_root: bool = False) -> tuple[Path, str]:
    """Resolve a workspace-relative path and guarantee it stays strictly inside ``root``.

    Blocks raw traversal, URL-encoded traversal, absolute paths, Windows ADS,
    reserved OS device names, null bytes, and symlink escapes.
    Returns ``(absolute_path, normalized_posix_relative_path)``.
    """
    if "\x00" in relative_path:
        raise WorkspaceSecurityError("Path contains null byte.")

    if _ENCODED_TRAVERSAL_RE.search(relative_path):
        decoded = unquote(relative_path)
        if ".." in decoded or "\\" in decoded or decoded.startswith("/") or "\x00" in decoded:
            raise WorkspaceSecurityError("URL-encoded directory traversal is not permitted.")

    normalized_input = relative_path.replace("\\", "/").strip()
    if normalized_input in {"", "."}:
        if allow_root:
            return root.resolve(), ""
        raise WorkspaceSecurityError("Relative path cannot be empty.")

    # Reject explicit absolute paths (POSIX, Windows drive, or UNC paths).
    candidate_rel = Path(normalized_input)
    if (
        candidate_rel.is_absolute()
        or normalized_input.startswith("/")
        or normalized_input.startswith("//")
        or (len(normalized_input) >= 2 and normalized_input[1] == ":")
    ):
        raise WorkspaceSecurityError("Absolute paths are not permitted inside workspace operations.")

    # Reject raw traversal segments and unsafe segment names before resolving.
    parts = [p for p in normalized_input.split("/") if p not in {"", "."}]
    for p in parts:
        if p == "..":
            raise WorkspaceSecurityError("Directory traversal ('..') is not permitted.")
        _check_segment_safety(p)

    resolved_root = root.resolve()
    joined = resolved_root.joinpath(*parts)

    # Check every existing ancestor and the target for symlinks escaping root.
    probe = resolved_root
    for p in parts:
        probe = probe / p
        if probe.is_symlink():
            link_target = probe.resolve(strict=False)
            try:
                link_target.relative_to(resolved_root)
            except ValueError as exc:
                raise WorkspaceSecurityError("Symlink target escapes the active workspace root.") from exc

    resolved_target = joined.resolve(strict=False)
    try:
        rel_after_resolve = resolved_target.relative_to(resolved_root)
    except ValueError as exc:
        raise WorkspaceSecurityError("Resolved path escapes the active workspace root.") from exc

    posix_rel = rel_after_resolve.as_posix()
    if posix_rel == "." and not allow_root:
        raise WorkspaceSecurityError("Operation cannot target the workspace root directory.")

    return resolved_target, "" if posix_rel == "." else posix_rel
