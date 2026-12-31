"""Fast offline code search using ripgrep (rg) when available, else Python fallback."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

from app.tools.filesystem import FilesystemWorkspaceService
from app.tools.filesystem.security import IGNORED_DIR_NAMES


def detect_ripgrep() -> str | None:
    return shutil.which("rg")


def search_code_fast(
    fs_service: FilesystemWorkspaceService,
    query: str,
    *,
    case_sensitive: bool = False,
    whole_word: bool = False,
    regex: bool = False,
    max_results: int = 200,
) -> dict[str, Any]:
    root = fs_service.get_active_workspace_root()
    if root is None or not query:
        return {"engine": "none", "query": query, "groups": [], "total_matches": 0}

    rg_exe = detect_ripgrep()
    if not rg_exe:
        res = fs_service.search_content(
            query,
            case_sensitive=case_sensitive,
            whole_word=whole_word,
            regex=regex,
            max_results=max_results,
        )
        return {"engine": "python", **res}

    argv = [rg_exe, "--json", "--max-count", "30", "--max-filesize", "1M"]
    if not case_sensitive:
        argv.append("-i")
    if whole_word:
        argv.append("-w")
    if not regex:
        argv.append("-F")
    for ignored in sorted(IGNORED_DIR_NAMES):
        argv.extend(["--glob", f"!{ignored}/**"])
    argv.extend(["--", query, str(root)])

    try:
        completed = subprocess.run(
            argv,
            cwd=str(root),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=15,
            check=False,
        )
    except Exception:
        res = fs_service.search_content(
            query,
            case_sensitive=case_sensitive,
            whole_word=whole_word,
            regex=regex,
            max_results=max_results,
        )
        return {"engine": "python", **res}

    by_path: dict[str, list[dict[str, Any]]] = {}
    total = 0
    for line in completed.stdout.decode("utf-8", errors="replace").splitlines():
        if total >= max_results:
            break
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("type") != "match":
            continue
        data = event.get("data") or {}
        path_text = (data.get("path") or {}).get("text") or ""
        try:
            rel = Path(path_text).resolve().relative_to(root.resolve()).as_posix()
        except Exception:
            rel = path_text.replace("\\", "/")
        line_num = int(data.get("line_number") or 1)
        submatches = data.get("submatches") or [{}]
        col = int((submatches[0] or {}).get("start") or 0) + 1
        preview = str((data.get("lines") or {}).get("text") or "").strip()[:240]
        by_path.setdefault(rel, []).append({"line": line_num, "column": col, "text": preview})
        total += 1

    groups = [{"path": p, "matches": m} for p, m in sorted(by_path.items())]
    return {"engine": "ripgrep", "query": query, "groups": groups, "total_matches": total}
