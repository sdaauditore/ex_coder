# Offline AI IDE — Standalone Windows Desktop App (Tauri 2)

A **fully offline AI coding IDE** inspired by Cursor, Google Antigravity, and Windsurf — packaged as a single standalone Windows NSIS `.exe` installer (**no Python, Node.js, or manual terminal required on the target PC**).

> **100% Local & Offline-First:** Zero cloud AI APIs, zero external CDNs, zero telemetry. All inference runs strictly against localhost Ollama (`http://127.0.0.1:11434`). **No LLM weights are bundled inside the installer.**

---

## Architecture

```mermaid
flowchart LR
    Tauri["Tauri 2 Shell (src-tauri/)"] --> UI["React + TypeScript + Monaco UI (src/)"]
    Tauri -- "Auto-start & graceful shutdown" --> Sidecar["PyInstaller Backend Sidecar (127.0.0.1:8010)"]
    UI -- "HTTP / WebSocket (localhost)" --> Sidecar
    Tauri <--> DB["Unified SQLite DB (WAL mode)"]
    Sidecar <--> DB
    Sidecar --> HW["Hardware Detection (CPU/RAM/GPU/Storage/OS)"]
    Sidecar --> Ollama["Local Ollama API (127.0.0.1:11434)"]
    Sidecar --> Tools["FS / Terminal / Git / Tree-sitter / Testing / Security"]
```

---

## Included Features (All 11 Backend Modules Ready)

1. **Desktop Foundation (Tauri 2):** `1440×900` window (min `1100×700`, resizable, centered, dark theme), custom multi-resolution PNG/ICO icons, Desktop & Start Menu shortcuts, bundled SQLite (`rusqlite`, WAL mode), and persistent first-launch detection (`Welcome` on first launch, `Main IDE` once setup completes).
2. **Real Hardware Detection & GPU Selection:** Detects CPU, RAM, multi-vendor GPUs (NVIDIA NVML/`nvidia-smi`, AMD, Intel + live Windows performance counters), storage volumes, and OS metadata. Supports **Auto**, **Manual per-GPU**, and **CPU-only** selection persisted in SQLite with conservative compatibility analysis (weights + KV cache + runtime overhead).
3. **Local Model Management (Ollama):** Auto-detects Ollama, lists/pulls/deletes models with live progress, shows hardware-matched model size recommendations, switches defaults live without restarting, and enforces localhost-only URLs.
4. **Full Monaco IDE Workspace:** Resizable dark shell, split Monaco editor with tabs & live diagnostics, command palette (`Ctrl+K` / `Ctrl+P`), project explorer, search, and persistent preferences.
5. **Real Filesystem Integration:** Atomic writes, encoding detection/preservation, external modification conflict checks (`409`), binary rejection, and ignored build/venv folders.
6. **Real Integrated Terminal:** PowerShell 7, Windows CMD, and Git Bash/Bash with WebSocket streaming, exit codes, tracked CWD, timeouts, process-tree termination, secret env redaction, and CSWSH `Origin` guard.
7. **AI Coding Assistant & Autonomous Agent:** Streaming chat with Monaco-tokenized XSS-safe code blocks and multi-file attachments, plus **ASK / PLAN / AGENT** modes, 12 real workspace tools, structured text-based tool-call parsing & strict argument validation, plan approval gate, Pause/Resume/Cancel, and live telemetry.
8. **Project Indexing & Persistent Memory:** Incremental Tree-sitter symbol extraction (Python/JS/TS), framework/dependency detection, and SQLite project memory injected into agent runs.
9. **Git Integration, Checkpoints & AI Code Review:** Status, staged/unstaged diffs, stage/unstage, commit, history, confirmed revert, automatic pre-mutation checkpoints, proposed diff previews, and AI code review.
10. **Advanced Debugging & Multi-Env Testing:** Real execution & failure parsing for **Python (`pytest`, `unittest`)**, **JavaScript (`npm`/Vitest/Jest/Mocha)**, **TypeScript (`tsc --noEmit`)**, **PHP (`php -l`, `phpunit`)**, and **MySQL-compatible SQL** (offline static validator). Clickable failure locations, located source files, AI failure diagnosis, and `RESOLVED` verification across re-runs.
11. **Security & Reliability:** Path traversal / URL-encoded / ADS / Windows reserved-name / symlink-escape blocking, expanded shell & Python risk classification, locked destructive-operation confirmation invariant, automatic external file backups & confirmed restore, agent concurrency guard, session recovery (`interrupted` after crash/restart), SQLite `PRAGMA integrity_check`, rotating logs, and React `ErrorBoundary`.

---

## Install & Run on Another Windows PC

Because this project builds a **standalone NSIS installer** with the Python backend bundled as a sidecar, **target PCs do NOT need Python, Node.js, Rust, or VS Build Tools.**

### 1. Install Offline AI IDE
Copy the installer file to the target PC and run it:
```text
src-tauri\target\release\bundle\nsis\Offline AI IDE_0.1.0_x64-setup.exe   (25.46 MiB)
```
- Installs per-user to `%LOCALAPPDATA%\Offline AI IDE\offline-ai-ide.exe`.
- Creates a **Desktop shortcut** (`Offline AI IDE`) and **Start Menu** entry.
- Bundles **WebView2 bootstrapper** fallback if WebView2 isn't already installed.

### 2. Install Ollama & Download a Coding Model (Required for AI Features)
Ollama and LLM weights are **not** bundled inside the installer. Run on the target PC while online once:

```powershell
# Install Ollama
winget install Ollama.Ollama

# Start Ollama (if not already running in the system tray)
ollama serve

# Pull a model matched to your RAM / GPU (or download inside Model Configuration in the app):
ollama pull qwen2.5-coder:1.5b   # ~1 GB, fast on CPU / shared memory
ollama pull qwen2.5-coder:3b     # ~2 GB, recommended for ~16 GB RAM CPU/integrated GPU
ollama pull qwen2.5-coder:7b     # ~4.6 GB, best quality if enough VRAM/free RAM
```

**Air-gapped (zero-internet) transfer:**
After running `ollama pull` on an online PC, install Ollama on the offline PC and copy:
```text
%USERPROFILE%\.ollama\models
```
to the exact same path on the offline PC.

### 3. First Launch Walkthrough
1. Launch **Offline AI IDE** from the Desktop shortcut or Start Menu.
2. **Welcome Screen** opens automatically on first launch.
3. **Hardware Setup:** Inspect real CPU, RAM, GPU(s), storage, OS, and compatibility analysis; pick **Auto**, a specific **GPU**, or **CPU-only Mode** (saved to SQLite).
4. **Model Configuration:** Confirm Ollama shows **Running** at `http://127.0.0.1:11434`, download or select a coding model, and click **Complete Setup & Open Main IDE**.
5. Subsequent launches open **Main IDE** directly (you can reset onboarding anytime in **Settings → Reset First-Launch Setup**).

---

## Persistent Data Locations (Windows)

| Data | Path |
| --- | --- |
| **Installed App & Sidecar** | `%LOCALAPPDATA%\Offline AI IDE\` |
| **Unified SQLite Database** | `%APPDATA%\com.local.offline-ai-ide.desktop\offline_ai_ide_config.db` |
| **Automatic File Backups** | `%APPDATA%\com.local.offline-ai-ide.desktop\backups\` |
| **Git Checkpoints (non-git)** | `%APPDATA%\com.local.offline-ai-ide.desktop\checkpoints\` |
| **Rotating Logs & Audit Log** | `%APPDATA%\com.local.offline-ai-ide.desktop\logs\` & `backend.log` |

---

## Folder Structure

```text
offline-ai-ide-desktop/
├── config/default.json          # Shared runtime defaults (port 8010, localhost origins)
├── scripts/
│   ├── generate_icons.py        # Pure-stdlib multi-res PNG & 6-frame ICO generator
│   └── build-windows.ps1        # Full build: icons → PyInstaller sidecar → frontend → NSIS .exe
├── src/                         # Desktop shell UI (Welcome, Hardware Setup, Model Config, Settings)
│   ├── components/SidebarNav.tsx
│   ├── screens/                 # Welcome, HardwareSetup, ModelConfig, MainIDE, Settings
│   ├── services/                # Tauri IPC config & hardware API client
│   └── ide/                     # Full Monaco IDE, chat, agent, git, terminal, testing, security UI
├── src-tauri/                   # Tauri 2 Rust shell, bundled rusqlite DB, sidecar lifecycle
│   ├── tauri.conf.json
│   ├── icons/
│   ├── binaries/                # PyInstaller target-triple sidecar (generated by build script)
│   └── src/                     # main.rs, lib.rs, db.rs, backend.rs
└── backend/
    ├── run_server.py            # Standalone loopback entrypoint (handles PyInstaller console=False)
    ├── offline_ai_ide_hw_backend.spec
    ├── requirements.txt
    ├── db.py                    # Shared SQLite hardware/GPU config store
    ├── hardware/                # cpu.py, memory.py, gpu.py, storage.py, system.py, detector.py
    ├── app/                     # FastAPI routers, agent, models, indexing, tools, security, db
    ├── tests/                   # Real host hardware detection & persistence tests
    └── tests_core/              # Core IDE, security, git, agent, testing, model & fs tests
```

---

## Building from Source (Windows)

### Build Prerequisites
- **Node.js 20+** and `npm`
- **Python 3.11+** (with `backend\.venv`)
- **Rust (`rustup`)** — `winget install Rustlang.Rustup`
- **Visual Studio 2022 C++ Build Tools (`VCTools`)**:
  ```powershell
  winget install Microsoft.VisualStudio.2022.BuildTools --override "--quiet --wait --norestart --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended"
  ```

### Build Installer
```powershell
.\scripts\build-windows.ps1
```
Output:
```text
src-tauri\target\release\bundle\nsis\Offline AI IDE_0.1.0_x64-setup.exe
```

### Development & Testing
```powershell
# Frontend dev & checks
npm install
npm run typecheck
npm run build
npx tauri dev

# Backend tests (from repo root)
$env:PYTHONPATH = "$PWD\backend"
.\backend\.venv\Scripts\python.exe -m pytest -v backend\tests backend\tests_core\test_health.py backend\tests_core\test_security.py backend\tests_core\test_testing.py backend\tests_core\test_git.py backend\tests_core\test_agent.py backend\tests_core\test_modes.py backend\tests_core\test_models.py backend\tests_core\test_filesystem.py backend\tests_core\test_assistant.py
```

---

## Troubleshooting

- **Hardware / IDE shows backend unreachable:** Check `%APPDATA%\com.local.offline-ai-ide.desktop\backend.log` and confirm port `8010` is free (`127.0.0.1:8010/api/health/live`).
- **Ollama shows offline or no models:** Run `ollama serve`, verify `http://127.0.0.1:11434/api/tags` responds, and pull at least one model (`ollama pull qwen2.5-coder:3b`).
- **Reset first-launch wizard:** Open **Settings → Reset First-Launch Setup**.
- **PowerShell blocks `.ps1` script:** Run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once.

---

## Known Limitations

- **No bundled LLM weights:** Users must install Ollama and pull models separately.
- **Optional CLI tools:** `phpunit`, `mysql`/`mariadb`, `sqlite3`, and `ripgrep` (`rg`) are optional; the IDE falls back gracefully (`php -l`, offline MySQL-compatible SQL static validator, Python code search) or reports `unavailable`.
- **OS-level kernel sandboxing:** Workspace containment is enforced at the application layer (path validation, secret env redaction, process-tree kills, approval policies, WebSocket `Origin` checks) rather than OS containers/AppContainer.
- **Monaco bundle size:** Locally bundled Monaco workers trigger Vite's >500 kB chunk-size warning so the IDE works completely offline without CDNs.
