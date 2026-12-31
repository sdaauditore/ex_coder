"""HTTP API routes for real workspace-scoped filesystem integration."""

from __future__ import annotations

import re
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.tools.filesystem import (
    BinaryFileError,
    ConfirmationRequiredError,
    FileConflictError,
    FilesystemWorkspaceService,
    WorkspaceSecurityError,
)

router = APIRouter(prefix="/fs", tags=["filesystem"])


class OpenWorkspaceRequest(BaseModel):
    path: str = Field(..., min_length=1)


class WriteFileRequest(BaseModel):
    path: str = Field(..., min_length=1)
    content: str
    encoding: str = Field(default="utf-8")
    expected_mtime_ns: int | None = Field(default=None)
    force: bool = Field(default=False)


class CreateFileRequest(BaseModel):
    path: str = Field(..., min_length=1)
    content: str = Field(default="")
    encoding: str = Field(default="utf-8")


class CreateFolderRequest(BaseModel):
    path: str = Field(..., min_length=1)


class RenameEntryRequest(BaseModel):
    old_path: str = Field(..., min_length=1)
    new_path: str = Field(..., min_length=1)


class DeleteEntryRequest(BaseModel):
    path: str = Field(..., min_length=1)
    confirm: bool = Field(default=False)


class StatFilesRequest(BaseModel):
    paths: list[str] = Field(default_factory=list)


def _fs(request: Request) -> FilesystemWorkspaceService:
    return request.app.state.fs_service


def _handle_error(exc: Exception) -> HTTPException:
    if isinstance(exc, WorkspaceSecurityError):
        return HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, FileNotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, (NotADirectoryError, IsADirectoryError, BinaryFileError, ConfirmationRequiredError)):
        return HTTPException(status_code=400, detail=str(exc))
    if isinstance(exc, FileConflictError):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, re.error):
        return HTTPException(status_code=400, detail=f"Invalid regular expression: {exc}")
    if isinstance(exc, ValueError):
        return HTTPException(status_code=400, detail=str(exc))
    return HTTPException(status_code=500, detail=str(exc))


@router.get("/workspace")
def get_workspace(request: Request) -> dict[str, Any]:
    return _fs(request).get_workspace_info()


@router.post("/workspace/open")
def open_workspace(body: OpenWorkspaceRequest, request: Request) -> dict[str, Any]:
    try:
        return _fs(request).open_workspace(body.path)
    except Exception as exc:
        raise _handle_error(exc) from exc


@router.get("/browse")
def browse_directories(
    request: Request,
    path: str | None = Query(default=None),
) -> dict[str, Any]:
    try:
        return _fs(request).browse_directories(path)
    except Exception as exc:
        raise _handle_error(exc) from exc


@router.get("/tree")
def get_tree(
    request: Request,
    path: str = Query(default=""),
) -> dict[str, Any]:
    try:
        return _fs(request).get_tree(relative_path=path)
    except Exception as exc:
        raise _handle_error(exc) from exc


@router.get("/file")
def read_file(
    request: Request,
    path: str = Query(..., min_length=1),
) -> dict[str, Any]:
    try:
        return _fs(request).read_file(path)
    except Exception as exc:
        raise _handle_error(exc) from exc


@router.put("/file")
def write_file(body: WriteFileRequest, request: Request) -> Any:
    try:
        return _fs(request).write_file(
            body.path,
            body.content,
            encoding=body.encoding,
            expected_mtime_ns=body.expected_mtime_ns,
            force=body.force,
        )
    except FileConflictError as exc:
        return JSONResponse(
            status_code=409,
            content={
                "detail": str(exc),
                "conflict": True,
                "disk_mtime_ns": exc.disk_mtime_ns,
                "disk_sha256": exc.disk_sha256,
            },
        )
    except Exception as exc:
        raise _handle_error(exc) from exc


@router.post("/file")
def create_file(body: CreateFileRequest, request: Request) -> dict[str, Any]:
    try:
        return _fs(request).create_file(body.path, body.content, encoding=body.encoding)
    except Exception as exc:
        raise _handle_error(exc) from exc


@router.post("/folder")
def create_folder(body: CreateFolderRequest, request: Request) -> dict[str, Any]:
    try:
        return _fs(request).create_folder(body.path)
    except Exception as exc:
        raise _handle_error(exc) from exc


@router.post("/rename")
def rename_entry(body: RenameEntryRequest, request: Request) -> dict[str, Any]:
    try:
        return _fs(request).rename_entry(body.old_path, body.new_path)
    except Exception as exc:
        raise _handle_error(exc) from exc


@router.delete("/entry")
def delete_entry(body: DeleteEntryRequest, request: Request) -> dict[str, Any]:
    try:
        return _fs(request).delete_entry(body.path, confirm=body.confirm)
    except Exception as exc:
        raise _handle_error(exc) from exc


@router.post("/stat")
def stat_files(body: StatFilesRequest, request: Request) -> dict[str, Any]:
    try:
        return {"files": _fs(request).stat_files(body.paths)}
    except Exception as exc:
        raise _handle_error(exc) from exc


@router.get("/search/files")
def search_files(
    request: Request,
    q: str = Query(default=""),
    limit: int = Query(default=100, ge=1, le=500),
) -> dict[str, Any]:
    try:
        return _fs(request).search_files(q, limit=limit)
    except Exception as exc:
        raise _handle_error(exc) from exc


@router.get("/search/content")
def search_content(
    request: Request,
    q: str = Query(default=""),
    case_sensitive: bool = Query(default=False),
    whole_word: bool = Query(default=False),
    regex: bool = Query(default=False),
    limit: int = Query(default=200, ge=1, le=500),
) -> dict[str, Any]:
    try:
        return _fs(request).search_content(
            q,
            case_sensitive=case_sensitive,
            whole_word=whole_word,
            regex=regex,
            max_results=limit,
        )
    except Exception as exc:
        raise _handle_error(exc) from exc
