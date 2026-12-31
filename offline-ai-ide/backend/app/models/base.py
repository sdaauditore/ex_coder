"""Provider-agnostic abstraction layer for local LLM inference engines."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import asdict, dataclass, field
from typing import Any, Literal


class ProviderError(RuntimeError):
    """Base error raised by a local model inference provider."""


class ProviderUnavailableError(ProviderError):
    """Raised when the local inference service cannot be reached."""


class ModelNotFoundError(ProviderError):
    """Raised when the requested model does not exist locally."""


@dataclass(frozen=True)
class ProviderStatus:
    """Live installation and reachability status of a local inference engine."""

    provider: str
    display_name: str
    base_url: str
    installed: bool
    running: bool
    version: str | None = None
    executable_path: str | None = None
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ModelInfo:
    """Metadata describing an installed local model."""

    name: str
    provider: str
    size_bytes: int
    modified_at: str | None = None
    digest: str | None = None
    family: str | None = None
    parameter_size: str | None = None
    quantization_level: str | None = None
    format: str | None = None
    available: bool = True
    loaded: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class RunningModelInfo:
    """Metadata describing a model currently loaded into memory by the engine."""

    name: str
    provider: str
    size_bytes: int = 0
    size_vram_bytes: int = 0
    expires_at: str | None = None
    parameter_size: str | None = None
    quantization_level: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class PullProgressEvent:
    """Normalized progress update while downloading a local model."""

    status: str
    digest: str | None = None
    completed: int | None = None
    total: int | None = None
    percent: float | None = None
    done: bool = False
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ChatMessage:
    """Single message passed to a local chat completion engine."""

    role: Literal["system", "user", "assistant"]
    content: str


@dataclass(frozen=True)
class ChatStreamEvent:
    """Normalized streaming event emitted during local chat generation."""

    type: Literal["status", "delta", "done", "error"]
    state: str | None = None
    content: str | None = None
    model: str | None = None
    error: str | None = None
    eval_count: int | None = None
    eval_duration_ms: float | None = None
    load_duration_ms: float | None = None
    tokens_per_sec: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {k: v for k, v in asdict(self).items() if v is not None}


@dataclass
class GenerationState:
    """Live runtime snapshot of model loading/generation activity."""

    status: Literal["idle", "loading", "generating", "error"] = "idle"
    model: str | None = None
    provider: str | None = None
    last_error: str | None = None
    last_tokens_per_sec: float | None = None
    last_duration_ms: float | None = None
    updated_at: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class ModelProvider(ABC):
    """Contract implemented by each local inference engine (e.g., Ollama, llama.cpp)."""

    provider_id: str
    display_name: str
    base_url: str

    @abstractmethod
    async def get_status(self) -> ProviderStatus:
        """Detect installation, version, and live service reachability."""

    @abstractmethod
    async def list_models(self) -> list[ModelInfo]:
        """Return models actually installed in the local engine."""

    @abstractmethod
    async def list_running_models(self) -> list[RunningModelInfo]:
        """Return models currently loaded in RAM/VRAM."""

    @abstractmethod
    def pull_model(self, name: str) -> AsyncIterator[PullProgressEvent]:
        """Stream download progress while installing a model."""

    @abstractmethod
    async def delete_model(self, name: str) -> None:
        """Remove an installed model from the local engine."""

    @abstractmethod
    def chat_stream(
        self,
        model: str,
        messages: list[ChatMessage],
        temperature: float | None = None,
    ) -> AsyncIterator[ChatStreamEvent]:
        """Stream generated response tokens from the local engine."""
