"""Workspace-scoped filesystem tools package."""

from app.tools.filesystem.encoding import BinaryFileError, decode_file_bytes, encode_file_text
from app.tools.filesystem.security import (
    IGNORED_DIR_NAMES,
    WorkspaceSecurityError,
    is_ignored_dir,
    resolve_workspace_path,
    validate_workspace_root,
)
from app.tools.filesystem.service import (
    ConfirmationRequiredError,
    FileConflictError,
    FilesystemWorkspaceService,
)

__all__ = [
    "BinaryFileError",
    "ConfirmationRequiredError",
    "FileConflictError",
    "FilesystemWorkspaceService",
    "IGNORED_DIR_NAMES",
    "WorkspaceSecurityError",
    "decode_file_bytes",
    "encode_file_text",
    "is_ignored_dir",
    "resolve_workspace_path",
    "validate_workspace_root",
]
