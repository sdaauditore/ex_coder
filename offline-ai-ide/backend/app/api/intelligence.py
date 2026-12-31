"""HTTP API routes for offline project indexing and persistent SQLite memory."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.indexing import MEMORY_CATEGORIES, ProjectIndexer, ProjectMemoryStore, search_code_fast
from app.tools.filesystem import FilesystemWorkspaceService

router = APIRouter(tags=["intelligence"])


class RunIndexRequest(BaseModel):
    incremental: bool = Field(default=True)


class CreateMemoryRequest(BaseModel):
    category: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1, max_length=200)
    content: str = Field(..., min_length=1, max_length=8000)


class UpdateMemoryRequest(BaseModel):
    category: str | None = Field(default=None)
    title: str | None = Field(default=None, max_length=200)
    content: str | None = Field(default=None, max_length=8000)


class ClearMemoryRequest(BaseModel):
    category: str | None = Field(default=None)
    confirm: bool = Field(default=False)


def _fs(request: Request) -> FilesystemWorkspaceService:
    return request.app.state.fs_service


def _indexer(request: Request) -> ProjectIndexer:
    return request.app.state.project_indexer


def _memory(request: Request) -> ProjectMemoryStore:
    return request.app.state.memory_store


def _require_root(request: Request):
    root = _fs(request).get_active_workspace_root()
    if root is None:
        raise HTTPException(
            status_code=400,
            detail="No active workspace directory is open.",
        )
    return root


@router.get("/index/status")
def get_index_status(request: Request) -> dict[str, Any]:
    root = _require_root(request)
    return _indexer(request).get_summary(root)


@router.post("/index/run")
def run_project_index(body: RunIndexRequest, request: Request) -> dict[str, Any]:
    root = _require_root(request)
    return _indexer(request).index_workspace(root, incremental=body.incremental)


@router.get("/index/search")
def search_project_index(
    request: Request,
    q: str = Query(default=""),
    kind: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    root = _require_root(request)
    return _indexer(request).search_index(root, q, kind=kind, limit=limit)


@router.get("/index/code-search")
def fast_code_search(
    request: Request,
    q: str = Query(default=""),
    case_sensitive: bool = Query(default=False),
    whole_word: bool = Query(default=False),
    regex: bool = Query(default=False),
    limit: int = Query(default=200, ge=1, le=500),
) -> dict[str, Any]:
    _require_root(request)
    return search_code_fast(
        _fs(request),
        q,
        case_sensitive=case_sensitive,
        whole_word=whole_word,
        regex=regex,
        max_results=limit,
    )


@router.get("/memory")
def list_memory(
    request: Request,
    category: str | None = Query(default=None),
    q: str | None = Query(default=None),
) -> dict[str, Any]:
    root = _require_root(request)
    entries = _memory(request).list_entries(root, category=category, query=q)
    return {"categories": list(MEMORY_CATEGORIES), "entries": entries}


@router.post("/memory")
def create_memory(body: CreateMemoryRequest, request: Request) -> dict[str, Any]:
    root = _require_root(request)
    try:
        return _memory(request).add_entry(
            root,
            category=body.category,
            title=body.title,
            content=body.content,
            source="user",
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.put("/memory/{entry_id}")
def update_memory(
    entry_id: int,
    body: UpdateMemoryRequest,
    request: Request,
) -> dict[str, Any]:
    try:
        return _memory(request).update_entry(
            entry_id,
            title=body.title,
            content=body.content,
            category=body.category,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/memory/{entry_id}")
def delete_memory(entry_id: int, request: Request) -> dict[str, Any]:
    deleted = _memory(request).delete_entry(entry_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Memory entry not found: {entry_id}")
    return {"deleted": entry_id}


@router.delete("/memory")
def clear_memory(body: ClearMemoryRequest, request: Request) -> dict[str, Any]:
    root = _require_root(request)
    try:
        count = _memory(request).clear_memory(root, category=body.category, confirm=body.confirm)
        return {"cleared": count, "category": body.category}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
