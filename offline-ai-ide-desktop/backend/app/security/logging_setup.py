"""Structured rotating file logging setup for backend reliability."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

_CONFIGURED_LOGGERS: set[str] = set()


def configure_rotating_logging(log_dir: Path, level_name: str = "INFO") -> Path:
    """Attach a rotating UTF-8 file handler to the application logger."""
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "offline_ai_ide.log"
    level = getattr(logging, level_name.upper(), logging.INFO)

    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )

    root_key = str(log_file.resolve())
    if root_key not in _CONFIGURED_LOGGERS:
        handler = RotatingFileHandler(
            str(log_file),
            maxBytes=2 * 1024 * 1024,  # 2 MB per file
            backupCount=5,
            encoding="utf-8",
        )
        handler.setLevel(level)
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s")
        )
        app_logger = logging.getLogger("offline_ai_ide")
        app_logger.addHandler(handler)
        app_logger.setLevel(level)
        _CONFIGURED_LOGGERS.add(root_key)

    return log_file
