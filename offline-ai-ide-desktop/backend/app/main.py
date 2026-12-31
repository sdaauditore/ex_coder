"""FastAPI application entrypoint for Offline AI IDE."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from db import ConfigStore
from hardware import HardwareDetector

from app.agent import AgentRunManager
from app.api.router import api_router
from app.config import Settings, load_settings
from app.db.database import Database
from app.indexing import ProjectIndexer, ProjectMemoryStore
from app.models.manager import ModelManager
from app.models.ollama import OllamaProvider
from app.security import (
    AuditLogger,
    BackupManager,
    SecurityPolicyManager,
    configure_rotating_logging,
)
from app.tools.filesystem import FilesystemWorkspaceService
from app.tools.git import GitService
from app.tools.terminal import TerminalProcessManager
from app.tools.testing import TestingService


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    resolved_settings = settings or load_settings()
    data_root = resolved_settings.db_path.parent
    log_dir = data_root / "logs"
    configure_rotating_logging(log_dir, resolved_settings.log_level)

    database = Database(resolved_settings.db_path)
    hw_store = ConfigStore(resolved_settings.db_path)
    hw_detector = HardwareDetector()
    security_policy = SecurityPolicyManager(database=database)
    audit_logger = AuditLogger(database=database, log_dir=log_dir)
    backup_manager = BackupManager(database=database, backup_root=data_root / "backups")

    fs_service = FilesystemWorkspaceService(
        database=database,
        backup_manager=backup_manager,
        policy_manager=security_policy,
        audit_logger=audit_logger,
    )
    terminal_manager = TerminalProcessManager()
    memory_store = ProjectMemoryStore(database=database)
    project_indexer = ProjectIndexer(database=database, memory_store=memory_store)
    git_service = GitService(
        database=database,
        checkpoint_root=data_root / "checkpoints",
    )
    testing_service = TestingService(database=database, project_indexer=project_indexer)

    model_manager = ModelManager(
        database=database,
        default_provider_id=resolved_settings.default_provider,
    )
    model_manager.register_provider(OllamaProvider(base_url=resolved_settings.ollama_base_url))
    agent_manager = AgentRunManager(
        model_manager=model_manager,
        fs_service=fs_service,
        terminal_manager=terminal_manager,
        memory_store=memory_store,
        project_indexer=project_indexer,
        git_service=git_service,
        testing_service=testing_service,
        database=database,
        policy_manager=security_policy,
        audit_logger=audit_logger,
    )

    logger = logging.getLogger("offline_ai_ide")

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        logger.info("Initializing SQLite database at %s", resolved_settings.db_path)
        database.initialize(app_version=resolved_settings.app_version)

        async def _bg_hw_scan() -> None:
            try:
                snap = await asyncio.to_thread(hw_detector.scan_full)
                hw_store.save_hardware_scan(snap)
                app.state.last_hw_scan = snap
            except Exception:
                logger.exception("Background initial hardware scan failed")

        app.state.initial_hw_scan_task = asyncio.create_task(_bg_hw_scan())
        logger.info(
            "%s backend v%s started (offline_mode=%s, ollama=%s)",
            resolved_settings.app_name,
            resolved_settings.app_version,
            resolved_settings.offline_mode,
            resolved_settings.ollama_base_url,
        )
        yield
        await terminal_manager.shutdown_all()
        logger.info("Shutting down %s backend", resolved_settings.app_name)

    app = FastAPI(
        title=f"{resolved_settings.app_name} Backend",
        version=resolved_settings.app_version,
        description="Local FastAPI backend for the fully offline AI coding IDE.",
        lifespan=lifespan,
    )

    app.state.settings = resolved_settings
    app.state.database = database
    app.state.model_manager = model_manager
    app.state.fs_service = fs_service
    app.state.terminal_manager = terminal_manager
    app.state.agent_manager = agent_manager
    app.state.memory_store = memory_store
    app.state.project_indexer = project_indexer
    app.state.git_service = git_service
    app.state.testing_service = testing_service
    app.state.security_policy = security_policy
    app.state.audit_logger = audit_logger
    app.state.backup_manager = backup_manager
    app.state.hw_store = hw_store
    app.state.hw_detector = hw_detector
    app.state.last_hw_scan = hw_store.load_hardware_scan()

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled exception on %s %s", request.method, request.url.path)
        audit_logger.record(
            "unhandled_exception",
            severity="critical",
            message=f"{exc.__class__.__name__}: {exc}",
            actor="backend",
            target=f"{request.method} {request.url.path}",
        )
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error. Details have been logged locally."},
        )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )

    app.include_router(api_router)

    @app.get("/", tags=["root"])
    def read_root() -> dict[str, str]:
        return {
            "service": "offline-ai-ide-backend",
            "version": resolved_settings.app_version,
            "health": "/api/health",
        }

    return app


app = create_app()
