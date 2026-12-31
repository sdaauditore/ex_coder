"""Configurable permission & command approval policies stored in SQLite."""

from __future__ import annotations

from typing import Any, Literal

from app.db.database import Database

POLICY_SETTING_KEY = "security.policy"
ApprovalPolicyMode = Literal["strict", "standard", "workspace_only"]

DEFAULT_POLICY: dict[str, Any] = {
    "approval_policy": "standard",
    "auto_backup_enabled": True,
    "backup_retention_count": 50,
    "max_command_timeout_seconds": 120,
    "max_file_size_mb": 2,
    "allow_shell_execution": True,
    "allow_python_execution": True,
    "max_concurrent_agent_runs": 1,
    # Locked invariant: cannot be turned off via settings.
    "block_destructive_without_confirm": True,
}


class SecurityPolicyManager:
    """Manages runtime security policy with hard safety invariants."""

    def __init__(self, database: Database) -> None:
        self._db = database

    def get_policy(self) -> dict[str, Any]:
        raw = self._db.get_setting(POLICY_SETTING_KEY, default={})
        stored = raw if isinstance(raw, dict) else {}
        merged = {**DEFAULT_POLICY, **stored}
        # Enforce hard invariants regardless of stored state.
        merged["block_destructive_without_confirm"] = True
        if merged["approval_policy"] not in {"strict", "standard", "workspace_only"}:
            merged["approval_policy"] = "standard"
        merged["backup_retention_count"] = max(5, min(200, int(merged["backup_retention_count"])))
        merged["max_command_timeout_seconds"] = max(5, min(600, int(merged["max_command_timeout_seconds"])))
        merged["max_file_size_mb"] = max(1, min(20, int(merged["max_file_size_mb"])))
        merged["max_concurrent_agent_runs"] = max(1, min(2, int(merged["max_concurrent_agent_runs"])))
        return merged

    def update_policy(self, patch: dict[str, Any]) -> dict[str, Any]:
        current = self.get_policy()
        allowed = {
            "approval_policy",
            "auto_backup_enabled",
            "backup_retention_count",
            "max_command_timeout_seconds",
            "max_file_size_mb",
            "allow_shell_execution",
            "allow_python_execution",
            "max_concurrent_agent_runs",
        }
        for key, value in patch.items():
            if key in allowed and value is not None:
                current[key] = value
        # Hard invariant cannot be weakened.
        current["block_destructive_without_confirm"] = True
        if current["approval_policy"] not in {"strict", "standard", "workspace_only"}:
            raise ValueError("approval_policy must be one of: strict, standard, workspace_only.")
        current["backup_retention_count"] = max(5, min(200, int(current["backup_retention_count"])))
        current["max_command_timeout_seconds"] = max(5, min(600, int(current["max_command_timeout_seconds"])))
        current["max_file_size_mb"] = max(1, min(20, int(current["max_file_size_mb"])))
        current["max_concurrent_agent_runs"] = max(1, min(2, int(current["max_concurrent_agent_runs"])))
        self._db.set_setting(POLICY_SETTING_KEY, current)
        return current
