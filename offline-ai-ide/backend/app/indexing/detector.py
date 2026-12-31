"""Offline detection of languages, frameworks, dependency files, and config files."""

from __future__ import annotations

import json
import re
from pathlib import Path

EXT_TO_LANGUAGE: dict[str, str] = {
    ".py": "python",
    ".pyi": "python",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".mts": "typescript",
    ".cts": "typescript",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".json": "json",
    ".html": "html",
    ".htm": "html",
    ".css": "css",
    ".scss": "scss",
    ".less": "less",
    ".md": "markdown",
    ".rs": "rust",
    ".go": "go",
    ".java": "java",
    ".cs": "csharp",
    ".cpp": "cpp",
    ".cc": "cpp",
    ".c": "c",
    ".h": "c",
    ".sql": "sql",
    ".yml": "yaml",
    ".yaml": "yaml",
    ".toml": "toml",
    ".ini": "ini",
    ".ps1": "powershell",
    ".bat": "bat",
    ".sh": "shell",
    ".xml": "xml",
    ".txt": "plaintext",
}

DEPENDENCY_FILENAMES = frozenset(
    {
        "package.json",
        "package-lock.json",
        "pnpm-lock.yaml",
        "yarn.lock",
        "requirements.txt",
        "requirements-dev.txt",
        "pyproject.toml",
        "pipfile",
        "pipfile.lock",
        "poetry.lock",
        "cargo.toml",
        "cargo.lock",
        "go.mod",
        "go.sum",
        "pom.xml",
        "build.gradle",
        "gemfile",
        "composer.json",
    }
)

CONFIG_PATTERNS = (
    re.compile(r"^tsconfig(\..+)?\.json$", re.IGNORECASE),
    re.compile(r"^vite\.config\.[a-z]+$", re.IGNORECASE),
    re.compile(r"^vitest\.config\.[a-z]+$", re.IGNORECASE),
    re.compile(r"^tailwind\.config\.[a-z]+$", re.IGNORECASE),
    re.compile(r"^postcss\.config\.[a-z]+$", re.IGNORECASE),
    re.compile(r"^eslint", re.IGNORECASE),
    re.compile(r"^\.prettierrc", re.IGNORECASE),
    re.compile(r"^\.env", re.IGNORECASE),
    re.compile(r"^\.gitignore$", re.IGNORECASE),
    re.compile(r"^tauri\.conf\.json$", re.IGNORECASE),
    re.compile(r"^pytest\.ini$", re.IGNORECASE),
    re.compile(r"^dockerfile", re.IGNORECASE),
    re.compile(r"^docker-compose", re.IGNORECASE),
    re.compile(r"^default\.json$", re.IGNORECASE),
)

_JS_FRAMEWORK_MAP = {
    "react": "React",
    "next": "Next.js",
    "vue": "Vue",
    "nuxt": "Nuxt",
    "svelte": "Svelte",
    "@angular/core": "Angular",
    "vite": "Vite",
    "tailwindcss": "Tailwind CSS",
    "typescript": "TypeScript",
    "monaco-editor": "Monaco Editor",
    "express": "Express",
    "@nestjs/core": "NestJS",
    "electron": "Electron",
    "@tauri-apps/api": "Tauri",
    "@tauri-apps/cli": "Tauri",
}

_PY_FRAMEWORK_MAP = {
    "fastapi": "FastAPI",
    "django": "Django",
    "flask": "Flask",
    "starlette": "Starlette",
    "pydantic": "Pydantic",
    "pytest": "Pytest",
    "sqlalchemy": "SQLAlchemy",
    "uvicorn": "Uvicorn",
    "httpx": "HTTPX",
    "tree-sitter": "Tree-sitter",
    "torch": "PyTorch",
    "numpy": "NumPy",
    "pandas": "Pandas",
}


def detect_language(path: str) -> str:
    p = Path(path)
    if p.name.lower() == "dockerfile":
        return "dockerfile"
    return EXT_TO_LANGUAGE.get(p.suffix.lower(), "other")


def is_dependency_file(filename: str) -> bool:
    lower = filename.lower()
    return (
        lower in DEPENDENCY_FILENAMES
        or (lower.startswith("requirements") and lower.endswith(".txt"))
        or lower.endswith(".csproj")
    )


def is_config_file(filename: str) -> bool:
    return any(pat.search(filename) for pat in CONFIG_PATTERNS)


def detect_frameworks(workspace_root: Path, dep_files: list[str], config_files: list[str]) -> list[str]:
    found: set[str] = set()

    for rel in dep_files:
        full = workspace_root / rel
        if not full.is_file():
            continue
        name = full.name.lower()
        try:
            text = full.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue

        if name == "package.json":
            try:
                data = json.loads(text)
                deps = {**(data.get("dependencies") or {}), **(data.get("devDependencies") or {})}
                for pkg, label in _JS_FRAMEWORK_MAP.items():
                    if pkg in deps:
                        found.add(label)
            except json.JSONDecodeError:
                pass
        elif name == "pyproject.toml" or name.startswith("requirements"):
            lower_text = text.lower()
            for pkg, label in _PY_FRAMEWORK_MAP.items():
                if re.search(rf"(?<![a-z0-9_-]){re.escape(pkg)}(?![a-z0-9_-])", lower_text):
                    found.add(label)
        elif name == "cargo.toml":
            lower_text = text.lower()
            if "tauri" in lower_text:
                found.add("Tauri")
            if "axum" in lower_text:
                found.add("Axum")
            if "actix-web" in lower_text:
                found.add("Actix Web")
            found.add("Rust / Cargo")
        elif name == "go.mod":
            found.add("Go Modules")

    for rel in config_files:
        lower = Path(rel).name.lower()
        if lower == "tauri.conf.json":
            found.add("Tauri")
        elif lower.startswith("dockerfile"):
            found.add("Docker")
        elif lower == "pytest.ini":
            found.add("Pytest")

    return sorted(found)
