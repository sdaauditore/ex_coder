"""Persistent security audit logger backed by SQLite and rotating JSONL file."""

from __future__ import annotations

import json
import logging
import threading
import uuid
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, Literal

from app.db.database import Database

AUDIT_SETTING_KEY = "security.audit_logs"
MAX_AUDIT_ENTRIES = 300
Severity = Literal["info", "warn", "high", "critical"]


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class AuditLogger:
    """Records security-relevant decisions, blocks, backups, and crashes."""

    def __init__(self, database: Database, log_dir: Path | None = None) -> None:
        self._db = database
        self._lock = threading.Lock()
        self._file_logger: logging.Logger | None = None
        if log_dir is not None:
            log_dir.mkdir(parents=True, exist_ok=True)
            audit_path = log_dir / "security_audit.jsonl"
            logger = logging.getLogger(f"offline_ai_ide.audit.{abs(hash(str(audit_path)))}")
            logger.setLevel(logging.INFO)
            logger.propagate = False
            if not logger.handlers:
                handler = RotatingFileHandler(
                    str(audit_path),
                    maxBytes=2 * 1024 * 1024,
                    backupCount=5,
                    encoding="utf-8",
                )
                handler.setFormatter(logging.Formatter("%(message)s"))
                logger.addHandler(handler)
            self._file_logger = logger

    def record(
        self,
        event: str,
        *,
        severity: Severity = "info",
        message: str,
        actor: str = "system",
        target: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        entry: dict[str, Any] = {
            "id": f"aud-{uuid.uuid4().hex[:8]}",
            "timestamp": _now_iso(),
            "event": event,
            "severity": severity,
            "actor": actor,
            "target": target,
            "message": message[:600],
            "metadata": metadata or {},
        }
        with self._lock:
            try:
                raw = self._db.get_setting(AUDIT_SETTING_KEY, default=[])
                items = list(raw) if isinstance(raw, list) else []
                items.insert(0, entry)
                self._db.set_setting(AUDIT_SETTING_KEY, items[:MAX_AUDIT_ENTRIES])
            except Exception:
                pass
            if self._file_logger is not None:
                try:
                    self._file_logger.info(json.dumps(entry, ensure_ascii=False))
                except Exception:
                    pass
        return entry

    def list_events(self, *, limit: int = 100, severity: str | None = None) -> list[dict[str, Any]]:
        raw = self._db.get_setting(AUDIT_SETTING_KEY, default=[])
        items = list(raw) if isinstance(raw, list) else []
        if severity and severity != "all":
            items = [e for e in items if e.get("severity") == severity]
        return items[: max(1, min(MAX_AUDIT_ENTRIES, limit))]

    def clear(self) -> int:
        with self._lock:
            raw = self._db.get_setting(AUDIT_SETTING_KEY, default=[])
            count = len(raw) if isinstance(raw, list) else 0
            self._db.set_setting(AUDIT_SETTING_KEY, [])
        return count
