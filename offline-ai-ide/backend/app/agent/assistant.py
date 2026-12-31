"""Read-only local coding assistant orchestrating context building and Ollama streaming."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

from app.agent.context import (
    DEFAULT_CONTEXT_BUDGET_CHARS,
    FileAttachment,
    SelectionAttachment,
    build_assistant_context,
)
from app.models.base import ChatMessage
from app.models.manager import ModelManager
from app.tools.filesystem import FilesystemWorkspaceService


class CodingAssistant:
    """Assembles relevant workspace context and streams answers from the local model.

    STRICTLY READ-ONLY: Never writes files or runs shell commands automatically.
    """

    def __init__(
        self,
        model_manager: ModelManager,
        fs_service: FilesystemWorkspaceService,
    ) -> None:
        self._models = model_manager
        self._fs = fs_service

    def prepare_context(
        self,
        *,
        user_query: str,
        mode: str | None = "ask",
        attached_files: list[FileAttachment] | None = None,
        selection: SelectionAttachment | None = None,
        error_context: str | None = None,
        include_project_context: bool = True,
        include_architecture: bool = True,
        max_context_chars: int = DEFAULT_CONTEXT_BUDGET_CHARS,
    ):
        return build_assistant_context(
            fs_service=self._fs,
            user_query=user_query,
            mode=mode,
            attached_files=attached_files,
            selection=selection,
            error_context=error_context,
            include_project_context=include_project_context,
            include_architecture=include_architecture,
            max_context_chars=max_context_chars,
        )

    async def stream_response(
        self,
        *,
        conversation: list[ChatMessage],
        model: str | None = None,
        provider_id: str | None = None,
        mode: str | None = "ask",
        temperature: float | None = None,
        attached_files: list[FileAttachment] | None = None,
        selection: SelectionAttachment | None = None,
        error_context: str | None = None,
        include_project_context: bool = True,
        include_architecture: bool = True,
        max_context_chars: int = DEFAULT_CONTEXT_BUDGET_CHARS,
    ) -> AsyncIterator[dict[str, Any]]:
        latest_user = next(
            (m.content for m in reversed(conversation) if m.role == "user"),
            "",
        )
        bundle = self.prepare_context(
            user_query=latest_user,
            mode=mode,
            attached_files=attached_files,
            selection=selection,
            error_context=error_context,
            include_project_context=include_project_context,
            include_architecture=include_architecture,
            max_context_chars=max_context_chars,
        )

        # Inform the UI of the exact context sent to the model before streaming starts.
        yield {"type": "context", **bundle.metadata_dict()}

        system_parts = [bundle.system_prompt]
        if bundle.context_blocks:
            system_parts.append(
                "## Workspace Context\n\n" + "\n\n".join(bundle.context_blocks)
            )
        composed_messages: list[ChatMessage] = [
            ChatMessage(role="system", content="\n\n".join(system_parts))
        ]
        for msg in conversation:
            if msg.role == "system":
                continue
            composed_messages.append(msg)

        async for event in self._models.chat_stream(
            messages=composed_messages,
            model=model,
            provider_id=provider_id,
            temperature=temperature,
        ):
            yield event.to_dict()
