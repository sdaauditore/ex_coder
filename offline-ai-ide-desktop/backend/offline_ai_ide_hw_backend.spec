# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the unified Offline AI IDE backend sidecar.

Bundles FastAPI, Uvicorn, hardware detection (psutil/CIM/NVML/nvidia-smi),
Ollama model manager, filesystem, terminal, Git, autonomous agent, Tree-sitter
indexing, multi-environment testing, and security modules.
Explicitly EXCLUDES LLM weights.
"""

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

hiddenimports = (
    collect_submodules("app")
    + collect_submodules("hardware")
    + collect_submodules("uvicorn")
    + collect_submodules("fastapi")
    + collect_submodules("starlette")
    + collect_submodules("pydantic")
    + [
        "db",
        "psutil",
        "httpx",
        "dotenv",
        "sqlite3",
        "tree_sitter",
        "tree_sitter_python",
        "tree_sitter_javascript",
        "tree_sitter_typescript",
    ]
)

datas = (
    collect_data_files("tree_sitter_python")
    + collect_data_files("tree_sitter_javascript")
    + collect_data_files("tree_sitter_typescript")
    + [("../config/default.json", "config")]
)

a = Analysis(
    ["run_server.py"],
    pathex=["."],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest", "tkinter", "matplotlib", "numpy", "pandas", "torch", "transformers", "tensorflow", "onnxruntime"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="offline-ai-ide-hw-backend",
    debug=False,
    strip=False,
    upx=False,
    console=False,
)
