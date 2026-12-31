"""Aggregated API router for Offline AI IDE."""

from fastapi import APIRouter

from app.api.agent import router as agent_router
from app.api.chat import router as chat_router
from app.api.fs import router as fs_router
from app.api.git import router as git_router
from app.api.hardware import router as hardware_router
from app.api.health import router as health_router
from app.api.intelligence import router as intelligence_router
from app.api.models import router as models_router
from app.api.security import router as security_router
from app.api.system import router as system_router
from app.api.terminal import router as terminal_router
from app.api.testing import router as testing_router

api_router = APIRouter(prefix="/api")
api_router.include_router(health_router)
api_router.include_router(hardware_router)
api_router.include_router(system_router)
api_router.include_router(models_router)
api_router.include_router(chat_router)
api_router.include_router(fs_router)
api_router.include_router(terminal_router)
api_router.include_router(agent_router)
api_router.include_router(intelligence_router)
api_router.include_router(git_router)
api_router.include_router(testing_router)
api_router.include_router(security_router)
