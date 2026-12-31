"""Standalone unified backend entrypoint for Offline AI IDE Desktop (Tauri sidecar)."""

from __future__ import annotations

import argparse
import os
import signal
import sys
from pathlib import Path

import uvicorn


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Offline AI IDE unified local backend")
    parser.add_argument("--host", default=os.getenv("OFFLINE_IDE_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.getenv("OFFLINE_IDE_PORT", "8010")))
    parser.add_argument("--data-dir", default=os.getenv("OFFLINE_IDE_DATA_DIR", ""))
    parser.add_argument("--ollama-url", default=os.getenv("OFFLINE_IDE_OLLAMA_BASE_URL", ""))
    parser.add_argument("--log-level", default=os.getenv("OFFLINE_IDE_LOG_LEVEL", "WARNING"))
    args = parser.parse_args(argv)

    if args.host not in {"127.0.0.1", "localhost", "::1"}:
        sys.stderr.write("Only loopback hosts are allowed in offline mode.\n")
        return 2

    os.environ["OFFLINE_IDE_HOST"] = args.host
    os.environ["OFFLINE_IDE_PORT"] = str(args.port)
    os.environ["OFFLINE_IDE_LOG_LEVEL"] = str(args.log_level).upper()

    if args.data_dir:
        p = Path(args.data_dir).expanduser().resolve()
        p.mkdir(parents=True, exist_ok=True)
        os.environ["OFFLINE_IDE_DATA_DIR"] = str(p)
        os.environ["OFFLINE_IDE_DB_PATH"] = str(p / "offline_ai_ide_config.db")
        log_target = p / "backend.log"
    else:
        log_target = Path(os.devnull)

    if args.ollama_url:
        os.environ["OFFLINE_IDE_OLLAMA_BASE_URL"] = args.ollama_url

    # Prevent uvicorn DefaultFormatter crash when frozen with console=False (stdout/stderr is None).
    if sys.stdout is None:
        sys.stdout = open(log_target, "a", encoding="utf-8", buffering=1)  # noqa: SIM115
    if sys.stderr is None:
        sys.stderr = open(log_target, "a", encoding="utf-8", buffering=1)  # noqa: SIM115

    backend_dir = Path(__file__).resolve().parent
    if str(backend_dir) not in sys.path:
        sys.path.insert(0, str(backend_dir))

    from app.main import create_app

    app = create_app()
    cfg = uvicorn.Config(
        app,
        host=args.host,
        port=args.port,
        log_level=str(args.log_level).lower(),
        access_log=False,
        log_config=None,
    )
    server = uvicorn.Server(cfg)
    app.state.uvicorn_server = server

    def _stop(_sig: int, _frame: object) -> None:
        server.should_exit = True

    signal.signal(signal.SIGINT, _stop)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _stop)

    server.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
