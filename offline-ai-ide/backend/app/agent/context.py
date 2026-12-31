"""Budget-aware project context builder for the local AI coding assistant."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any

from app.agent.prompts import build_system_prompt
from app.tools.filesystem import BinaryFileError, FilesystemWorkspaceService, WorkspaceSecurityError

DEFAULT_CONTEXT_BUDGET_CHARS = 14_000
MIN_CONTEXT_BUDGET_CHARS = 4_000
MAX_CONTEXT_BUDGET_CHARS = 48_000
MAX_ARCHITECTURE_CHARS = 1_800
MAX_SINGLE_FILE_CHARS = 5_500
MAX_RELEVANT_FILES = 3

_STOPWORDS = frozenset(
    {
        "the", "and", "for", "with", "that", "this", "from", "what", "when", "where",
        "which", "how", "why", "can", "could", "should", "would", "will", "into",
        "about", "have", "has", "does", "make", "code", "file", "files", "function",
        "method", "class", "error", "help", "please", "explain", "show", "give",
        "write", "create", "update", "change", "fix", "add", "use", "using", "all",
        "your", "our", "you", "are", "was", "were", "not", "but", "they", "them",
        "project", "repo", "workspace", "module", "script",
    }
)

_TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_.\-/]{2,}")


@dataclass(frozen=True)
class FileAttachment:
    path: str
    content: str | None = None


@dataclass(frozen=True)
class SelectionAttachment:
    path: str
    content: str
    start_line: int | None = None
    end_line: int | None = None


@dataclass(frozen=True)
class ContextSource:
    kind: str
    label: str
    path: str | None
    chars: int
    truncated: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ContextBundle:
    system_prompt: str
    context_blocks: list[str]
    sources: list[ContextSource]
    total_chars: int
    budget_chars: int

    def metadata_dict(self) -> dict[str, Any]:
        return {
            "sources": [s.to_dict() for s in self.sources],
            "total_chars": self.total_chars,
            "budget_chars": self.budget_chars,
        }


def extract_search_terms(query: str, max_terms: int = 6) -> list[str]:
    """Extract high-signal technical identifiers and keywords from a prompt."""
    seen: set[str] = set()
    terms: list[str] = []
    for match in _TOKEN_RE.findall(query):
        cleaned = match.strip(".-/")
        lower = cleaned.lower()
        if len(lower) < 3 or lower in _STOPWORDS or lower in seen:
            continue
        seen.add(lower)
        terms.append(cleaned)
        if len(terms) >= max_terms:
            break
    return terms


def _truncate_text(text: str, max_chars: int) -> tuple[str, bool]:
    if len(text) <= max_chars:
        return text, False
    head = int(max_chars * 0.75)
    tail = max_chars - head - 48
    if tail < 0:
        return text[:max_chars], True
    return f"{text[:head]}\n\n... [truncated {len(text) - max_chars} chars] ...\n\n{text[-tail:]}", True


def build_architecture_summary(
    fs_service: FilesystemWorkspaceService,
    max_chars: int = MAX_ARCHITECTURE_CHARS,
) -> str | None:
    """Build a compact outline of the workspace directory tree."""
    try:
        tree_resp = fs_service.get_tree()
    except Exception:
        return None

    lines: list[str] = [f"Project root: {tree_resp['name']}"]
    max_lines = 55

    def walk(nodes: list[dict[str, Any]], depth: int) -> None:
        if depth > 3 or len(lines) >= max_lines:
            return
        indent = "  " * depth
        for node in nodes:
            if len(lines) >= max_lines:
                lines.append(f"{indent}... (more entries omitted)")
                return
            suffix = "/" if node["type"] == "folder" else ""
            lines.append(f"{indent}{node['name']}{suffix}")
            if node["type"] == "folder" and node.get("children"):
                walk(node["children"], depth + 1)

    walk(tree_resp.get("tree") or [], 0)
    summary = "\n".join(lines)
    trimmed, _ = _truncate_text(summary, max_chars)
    return trimmed


def find_relevant_files(
    fs_service: FilesystemWorkspaceService,
    query: str,
    exclude_paths: set[str],
    max_files: int = MAX_RELEVANT_FILES,
) -> list[str]:
    """Rank workspace files relevant to the user's question without dumping the whole repo."""
    if fs_service.get_active_workspace_root() is None:
        return []

    terms = extract_search_terms(query)
    if not terms:
        return []

    scores: dict[str, int] = {}

    for term in terms:
        try:
            name_hits = fs_service.search_files(term, limit=12).get("results", [])
            for item in name_hits:
                rel = item["path"]
                if rel in exclude_paths:
                    continue
                scores[rel] = scores.get(rel, 0) + 4
        except Exception:
            pass

        try:
            content_hits = fs_service.search_content(term, max_results=30).get("groups", [])
            for grp in content_hits:
                rel = grp["path"]
                if rel in exclude_paths:
                    continue
                scores[rel] = scores.get(rel, 0) + min(len(grp.get("matches", [])), 5)
        except Exception:
            pass

    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    return [path for path, _ in ranked[:max_files]]


def build_assistant_context(
    *,
    fs_service: FilesystemWorkspaceService,
    user_query: str,
    mode: str | None = "ask",
    attached_files: list[FileAttachment] | None = None,
    selection: SelectionAttachment | None = None,
    error_context: str | None = None,
    include_project_context: bool = True,
    include_architecture: bool = True,
    max_context_chars: int = DEFAULT_CONTEXT_BUDGET_CHARS,
) -> ContextBundle:
    """Assemble relevant, strictly budgeted context for a local coding prompt."""
    budget = max(MIN_CONTEXT_BUDGET_CHARS, min(MAX_CONTEXT_BUDGET_CHARS, int(max_context_chars)))
    remaining = budget

    blocks: list[str] = []
    sources: list[ContextSource] = []
    included_paths: set[str] = set()

    # 1. Explicit code selection from Monaco editor (highest signal).
    if selection and selection.content.strip():
        snippet, was_trunc = _truncate_text(selection.content, min(remaining, 3_500))
        range_label = (
            f" (lines {selection.start_line}-{selection.end_line})"
            if selection.start_line and selection.end_line
            else ""
        )
        block = f"Selected code snippet from `{selection.path}`{range_label}:\n```\n{snippet}\n```"
        blocks.append(block)
        remaining -= len(snippet)
        sources.append(
            ContextSource(
                kind="selection",
                label=f"{selection.path}{range_label}",
                path=selection.path,
                chars=len(snippet),
                truncated=was_trunc,
            )
        )

    # 2. Explicitly pasted/attached error message or traceback.
    if error_context and error_context.strip() and remaining > 250:
        err_text, was_trunc = _truncate_text(error_context.strip(), min(remaining, 2_500))
        blocks.append(f"Error / traceback provided by user:\n```text\n{err_text}\n```")
        remaining -= len(err_text)
        sources.append(
            ContextSource(
                kind="error",
                label="Error context",
                path=None,
                chars=len(err_text),
                truncated=was_trunc,
            )
        )

    # 3. Explicitly attached workspace files (use provided content or read live from disk).
    for item in attached_files or []:
        if remaining < 200:
            break
        rel_path = item.path.strip()
        if not rel_path or rel_path in included_paths:
            continue

        raw_content = item.content
        if raw_content is None:
            try:
                raw_content = fs_service.read_file(rel_path)["content"]
            except (FileNotFoundError, BinaryFileError, WorkspaceSecurityError, ValueError, OSError):
                continue

        cap = min(remaining, MAX_SINGLE_FILE_CHARS)
        trimmed, was_trunc = _truncate_text(raw_content, cap)
        blocks.append(f"Attached file `{rel_path}`:\n```\n{trimmed}\n```")
        remaining -= len(trimmed)
        included_paths.add(rel_path)
        sources.append(
            ContextSource(
                kind="attached_file",
                label=rel_path,
                path=rel_path,
                chars=len(trimmed),
                truncated=was_trunc,
            )
        )

    # 4. Compact project architecture outline.
    if include_architecture and remaining > 400:
        arch = build_architecture_summary(fs_service, max_chars=min(MAX_ARCHITECTURE_CHARS, remaining // 2))
        if arch:
            blocks.append(f"Project architecture summary:\n```text\n{arch}\n```")
            remaining -= len(arch)
            sources.append(
                ContextSource(
                    kind="architecture",
                    label="Project structure",
                    path=None,
                    chars=len(arch),
                )
            )

    # 5. Auto-retrieved relevant files (never sends the whole repo).
    if include_project_context and remaining > 600:
        search_input = f"{user_query} {error_context or ''}".strip()
        candidates = find_relevant_files(fs_service, search_input, included_paths, max_files=MAX_RELEVANT_FILES)
        for rel_path in candidates:
            if remaining < 400:
                break
            try:
                content = fs_service.read_file(rel_path)["content"]
            except (FileNotFoundError, BinaryFileError, WorkspaceSecurityError, ValueError, OSError):
                continue

            cap = min(remaining, 2_800)
            trimmed, was_trunc = _truncate_text(content, cap)
            blocks.append(f"Relevant project file `{rel_path}` (auto-selected):\n```\n{trimmed}\n```")
            remaining -= len(trimmed)
            included_paths.add(rel_path)
            sources.append(
                ContextSource(
                    kind="relevant_file",
                    label=rel_path,
                    path=rel_path,
                    chars=len(trimmed),
                    truncated=was_trunc,
                )
            )

    total_chars = sum(s.chars for s in sources)
    return ContextBundle(
        system_prompt=build_system_prompt(mode),
        context_blocks=blocks,
        sources=sources,
        total_chars=total_chars,
        budget_chars=budget,
    )
