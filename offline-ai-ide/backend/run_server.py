"""Standalone backend entrypoint used by the Tauri desktop shell and PyInstaller sidecar.

Supports explicit --host, --port, and --data-dir arguments so packaged desktop
installs store SQLite, backups, checkpoints, and rotating logs inside the OS
user-data directory rather than a read-only installation folder.
"""

from __future__ import annotations

import argparse
import os
import signal
import sys
from pathlib import Path

import uvicorn


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Offline AI IDE local backend server")
    parser.add_argument("--host", default=os.getenv("OFFLINE_IDE_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.getenv("OFFLINE_IDE_PORT", "8000")))
    parser.add_argument(
        "--data-dir",
        default=os.getenv("OFFLINE_IDE_DATA_DIR", ""),
        help="Optional directory for SQLite DB, backups, checkpoints, and logs.",
    )
    parser.add_argument(
        "--ollama-url",
        default=os.getenv("OFFLINE_IDE_OLLAMA_BASE_URL", ""),
        help="Optional local Ollama base URL (localhost only).",
    )
    parser.add_argument("--log-level", default=os.getenv("OFFLINE_IDE_LOG_LEVEL", "INFO"))
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)

    # Restrict listening to loopback addresses in offline desktop mode.
    if args.host not in {"127.0.0.1", "localhost", "::1"}:
        sys.stderr.write(
            f"Refusing to bind non-loopback host {args.host!r} in offline mode. "
            "Use 127.0.0.1, localhost, or ::1.\n"
        )
        return 2

    os.environ["OFFLINE_IDE_HOST"] = args.host
    os.environ["OFFLINE_IDE_PORT"] = str(args.port)
    os.environ["OFFLINE_IDE_LOG_LEVEL"] = str(args.log_level).upper()

    if args.data_dir:
        data_path = Path(args.data_dir).expanduser().resolve()
        data_path.mkdir(parents=True, exist_ok=True)
        os.environ["OFFLINE_IDE_DB_PATH"] = str(data_path / "offline_ai_ide.db")

    if args.ollama_url:
        os.environ["OFFLINE_IDE_OLLAMA_BASE_URL"] = args.ollama_url

    # Ensure `app` package resolves when launched from repo or frozen bundle.
    backend_dir = Path(__file__).resolve().parent
    if str(backend_dir) not in sys.path:
        sys.path.insert(0, str(backend_dir))

    from app.main import create_app

    app = create_app()
    config = uvicorn.Config(
        app,
        host=args.host,
        port=args.port,
        log_level=str(args.log_level).lower(),
        access_log=False,
    )
    server = uvicorn.Server(config)
    app.state.uvicorn_server = server

    def _request_graceful_exit(_signum: int, _frame: object) -> None:
        server.should_exit = True

    signal.signal(signal.SIGINT, _request_graceful_exit)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _request_graceful_exit)

    server.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
