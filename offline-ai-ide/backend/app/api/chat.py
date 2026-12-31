"""HTTP API routes for the read-only local AI coding assistant."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any, Literal

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.agent import (
    DEFAULT_CONTEXT_BUDGET_CHARS,
    CodingAssistant,
    FileAttachment,
    SelectionAttachment,
)
from app.models.base import ChatMessage, ProviderError

router = APIRouter(prefix="/chat", tags=["chat"])


class ChatMessageInput(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str = Field(..., min_length=1)


class FileContextInput(BaseModel):
    path: str
    content: str | None = Field(default=None)


class SelectionContextInput(BaseModel):
    path: str
    content: str
    start_line: int | None = Field(default=None)
    end_line: int | None = Field(default=None)


class ContextPreviewRequest(BaseModel):
    query: str = Field(default="")
    mode: str | None = Field(default="ask")
    attached_files: list[FileContextInput] = Field(default_factory=list)
    selection: SelectionContextInput | None = Field(default=None)
    error_context: str | None = Field(default=None)
    include_project_context: bool = Field(default=True)
    include_architecture: bool = Field(default=True)
    max_context_chars: int = Field(default=DEFAULT_CONTEXT_BUDGET_CHARS, ge=4000, le=48000)


class ChatStreamRequest(BaseModel):
    messages: list[ChatMessageInput] = Field(..., min_length=1)
    model: str | None = Field(default=None)
    provider: str | None = Field(default=None)
    mode: str | None = Field(default="ask")
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    # Single-file legacy field kept for compatibility + multi-file attachments.
    attached_file: FileContextInput | None = Field(default=None)
    attached_files: list[FileContextInput] = Field(default_factory=list)
    selection: SelectionContextInput | None = Field(default=None)
    error_context: str | None = Field(default=None)
    include_project_context: bool = Field(default=True)
    include_architecture: bool = Field(default=True)
    max_context_chars: int = Field(default=DEFAULT_CONTEXT_BUDGET_CHARS, ge=4000, le=48000)


def _assistant(request: Request) -> CodingAssistant:
    return CodingAssistant(
        model_manager=request.app.state.model_manager,
        fs_service=request.app.state.fs_service,
    )


def _collect_attachments(body: ChatStreamRequest) -> list[FileAttachment]:
    attachments: list[FileAttachment] = []
    if body.attached_file is not None:
        attachments.append(FileAttachment(path=body.attached_file.path, content=body.attached_file.content))
    for item in body.attached_files:
        attachments.append(FileAttachment(path=item.path, content=item.content))
    return attachments


@router.post("/context-preview")
def preview_context(body: ContextPreviewRequest, request: Request) -> dict[str, Any]:
    """Preview which project files and char counts will be included for a prompt."""
    bundle = _assistant(request).prepare_context(
        user_query=body.query,
        mode=body.mode,
        attached_files=[FileAttachment(path=f.path, content=f.content) for f in body.attached_files],
        selection=(
            SelectionAttachment(
                path=body.selection.path,
                content=body.selection.content,
                start_line=body.selection.start_line,
                end_line=body.selection.end_line,
            )
            if body.selection
            else None
        ),
        error_context=body.error_context,
        include_project_context=body.include_project_context,
        include_architecture=body.include_architecture,
        max_context_chars=body.max_context_chars,
    )
    return bundle.metadata_dict()


@router.post("/stream")
async def stream_chat(
    body: ChatStreamRequest,
    request: Request,
) -> StreamingResponse:
    """Stream real generated responses with smart read-only workspace context."""
    assistant = _assistant(request)
    conversation = [ChatMessage(role=m.role, content=m.content) for m in body.messages]
    attachments = _collect_attachments(body)
    selection = (
        SelectionAttachment(
            path=body.selection.path,
            content=body.selection.content,
            start_line=body.selection.start_line,
            end_line=body.selection.end_line,
        )
        if body.selection
        else None
    )

    async def event_stream() -> AsyncIterator[bytes]:
        try:
            async for event in assistant.stream_response(
                conversation=conversation,
                model=body.model,
                provider_id=body.provider,
                mode=body.mode,
                temperature=body.temperature,
                attached_files=attachments,
                selection=selection,
                error_context=body.error_context,
                include_project_context=body.include_project_context,
                include_architecture=body.include_architecture,
                max_context_chars=body.max_context_chars,
            ):
                if await request.is_disconnected():
                    break
                yield (json.dumps(event) + "\n").encode("utf-8")
        except ProviderError as exc:
            err_payload = {"type": "error", "error": str(exc)}
            yield (json.dumps(err_payload) + "\n").encode("utf-8")

    return StreamingResponse(
        event_stream(),
        media_type="application/x-ndjson",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
