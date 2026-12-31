"""Central manager coordinating model providers, defaults, and generation state."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import datetime, timezone
from typing import Any

from app.db.database import Database
from app.models.base import (
    ChatMessage,
    ChatStreamEvent,
    GenerationState,
    ModelInfo,
    ModelProvider,
    ProviderError,
    ProviderStatus,
    PullProgressEvent,
    RunningModelInfo,
)

DEFAULT_MODEL_KEY = "default_model"
ACTIVE_PROVIDER_KEY = "active_provider"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class ModelManager:
    """Provider registry + SQLite-backed default model + runtime generation tracker."""

    def __init__(
        self,
        database: Database,
        default_provider_id: str = "ollama",
    ) -> None:
        self._db = database
        self._providers: dict[str, ModelProvider] = {}
        self._default_provider_id = default_provider_id
        self.generation_state = GenerationState(updated_at=_now_iso())

    def register_provider(self, provider: ModelProvider) -> None:
        self._providers[provider.provider_id] = provider

    def list_provider_descriptors(self) -> list[dict[str, str]]:
        return [
            {
                "id": p.provider_id,
                "display_name": p.display_name,
                "base_url": p.base_url,
            }
            for p in self._providers.values()
        ]

    def get_active_provider_id(self) -> str:
        stored = self._db.get_setting(ACTIVE_PROVIDER_KEY)
        if isinstance(stored, str) and stored in self._providers:
            return stored
        return self._default_provider_id

    def get_provider(self, provider_id: str | None = None) -> ModelProvider:
        target = provider_id or self.get_active_provider_id()
        provider = self._providers.get(target)
        if provider is None:
            raise ProviderError(f"Unknown model provider: '{target}'.")
        return provider

    def get_default_model(self) -> str | None:
        stored = self._db.get_setting(DEFAULT_MODEL_KEY)
        if isinstance(stored, str) and stored.strip():
            return stored.strip()
        return None

    def set_default_model(self, model_name: str | None, provider_id: str | None = None) -> dict[str, Any]:
        if provider_id is not None:
            if provider_id not in self._providers:
                raise ProviderError(f"Unknown model provider: '{provider_id}'.")
            self._db.set_setting(ACTIVE_PROVIDER_KEY, provider_id)

        if model_name is None or not model_name.strip():
            self._db.delete_setting(DEFAULT_MODEL_KEY)
            saved_model = None
        else:
            saved_model = model_name.strip()
            self._db.set_setting(DEFAULT_MODEL_KEY, saved_model)

        return {
            "default_model": saved_model,
            "provider": self.get_active_provider_id(),
        }

    async def get_status(self, provider_id: str | None = None) -> dict[str, Any]:
        provider = self.get_provider(provider_id)
        status: ProviderStatus = await provider.get_status()
        running: list[RunningModelInfo] = []
        if status.running:
            try:
                running = await provider.list_running_models()
            except ProviderError:
                running = []

        return {
            "provider": status.to_dict(),
            "providers": self.list_provider_descriptors(),
            "default_model": self.get_default_model(),
            "running_models": [m.to_dict() for m in running],
            "generation": self.generation_state.to_dict(),
        }

    async def list_models(self, provider_id: str | None = None) -> dict[str, Any]:
        provider = self.get_provider(provider_id)
        status = await provider.get_status()
        models: list[ModelInfo] = []
        running: list[RunningModelInfo] = []

        if status.running:
            models = await provider.list_models()
            try:
                running = await provider.list_running_models()
            except ProviderError:
                running = []

        return {
            "provider": status.to_dict(),
            "default_model": self.get_default_model(),
            "models": [m.to_dict() for m in models],
            "running_models": [r.to_dict() for r in running],
            "generation": self.generation_state.to_dict(),
        }

    async def pull_model(
        self,
        name: str,
        provider_id: str | None = None,
    ) -> AsyncIterator[PullProgressEvent]:
        provider = self.get_provider(provider_id)
        async for event in provider.pull_model(name):
            yield event

    async def delete_model(self, name: str, provider_id: str | None = None) -> dict[str, Any]:
        provider = self.get_provider(provider_id)
        await provider.delete_model(name)
        cleared_default = False
        if self.get_default_model() == name:
            self._db.delete_setting(DEFAULT_MODEL_KEY)
            cleared_default = True
        return {
            "deleted": name,
            "provider": provider.provider_id,
            "cleared_default": cleared_default,
            "default_model": self.get_default_model(),
        }

    async def chat_stream(
        self,
        messages: list[ChatMessage],
        model: str | None = None,
        provider_id: str | None = None,
        temperature: float | None = None,
    ) -> AsyncIterator[ChatStreamEvent]:
        provider = self.get_provider(provider_id)
        target_model = (model or "").strip() or self.get_default_model()
        if not target_model:
            msg = "No model selected. Install a model and select a default in Model Management."
            self.generation_state = GenerationState(
                status="error",
                model=None,
                provider=provider.provider_id,
                last_error=msg,
                updated_at=_now_iso(),
            )
            yield ChatStreamEvent(type="error", error=msg)
            return

        self.generation_state = GenerationState(
            status="loading",
            model=target_model,
            provider=provider.provider_id,
            updated_at=_now_iso(),
        )

        try:
            async for event in provider.chat_stream(
                model=target_model,
                messages=messages,
                temperature=temperature,
            ):
                if event.type == "status" and event.state in {"loading", "generating"}:
                    self.generation_state.status = event.state  # type: ignore[assignment]
                    self.generation_state.updated_at = _now_iso()
                elif event.type == "error":
                    self.generation_state = GenerationState(
                        status="error",
                        model=target_model,
                        provider=provider.provider_id,
                        last_error=event.error,
                        updated_at=_now_iso(),
                    )
                elif event.type == "done":
                    self.generation_state = GenerationState(
                        status="idle",
                        model=target_model,
                        provider=provider.provider_id,
                        last_tokens_per_sec=event.tokens_per_sec,
                        last_duration_ms=event.eval_duration_ms,
                        updated_at=_now_iso(),
                    )
                yield event
        finally:
            if self.generation_state.status in {"loading", "generating"}:
                self.generation_state = GenerationState(
                    status="idle",
                    model=target_model,
                    provider=provider.provider_id,
                    updated_at=_now_iso(),
                )
