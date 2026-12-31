# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller specification for the Offline AI IDE FastAPI backend sidecar.

Produces a standalone single-file executable containing FastAPI, Uvicorn,
Pydantic, SQLite integration, Tree-sitter grammars, and IDE backend modules.
Explicitly EXCLUDES LLM weights, frontend node_modules, and test suites.
"""

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

hiddenimports = (
    collect_submodules("app")
    + collect_submodules("uvicorn")
    + collect_submodules("fastapi")
    + collect_submodules("starlette")
    + collect_submodules("pydantic")
    + [
        "tree_sitter",
        "tree_sitter_python",
        "tree_sitter_javascript",
        "tree_sitter_typescript",
        "httpx",
        "dotenv",
        "sqlite3",
    ]
)

datas = (
    collect_data_files("tree_sitter_python")
    + collect_data_files("tree_sitter_javascript")
    + collect_data_files("tree_sitter_typescript")
    + [("../config/default.json", "config")]
)

excludes = [
    "pytest",
    "tkinter",
    "matplotlib",
    "numpy",
    "pandas",
    "torch",
    "transformers",
    "tensorflow",
    "onnxruntime",
]

a = Analysis(
    ["run_server.py"],
    pathex=["."],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="offline-ai-ide-backend",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    target_arch=None,
)
