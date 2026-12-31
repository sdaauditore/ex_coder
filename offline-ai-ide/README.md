# Offline AI IDE

A **fully offline AI coding IDE** inspired by Claude Code, Google Antigravity, and Cursor — built with **FastAPI**, **React + TypeScript + Vite + Tailwind CSS v4**, **Monaco Editor**, **SQLite**, **Tree-sitter**, and a **Tauri 2** desktop shell.

> **100% Local & Offline-First:** Zero cloud AI APIs, zero external CDNs, zero telemetry. All inference runs strictly against `localhost` Ollama (`http://127.0.0.1:11434`). All file, terminal, Git, indexing, testing, backup, and security operations stay strictly scoped to the selected workspace.

## Architecture

```mermaid
flowchart LR
    Tauri["Tauri 2 Desktop Shell (src-tauri/)"] --> Frontend["React + TypeScript + Monaco UI (frontend/)"]
    Frontend -- "HTTP / WebSocket (127.0.0.1:8000)" --> Backend["FastAPI Backend (backend/)"]
    Backend --> Ollama["Local Ollama API (127.0.0.1:11434)"]
    Backend --> DB["SQLite WAL Database (data/offline_ai_ide.db)"]
    Backend --> FS["Filesystem + Backups (data/backups/)"]
    Backend --> Term["Terminal (PowerShell / CMD / Bash)"]
    Backend --> Git["Git + Checkpoints (data/checkpoints/)"]
    Backend --> Index["Tree-sitter Index + Memory"]
    Backend --> Testing["Multi-env Test Runner & Debugger"]
    Backend --> Security["Policy, Audit Logs & Integrity"]
```

## Completed Features

1. **IDE Workspace Shell (Dark Theme):** Resizable panels, split Monaco editor with tabs & live diagnostics, command palette (`Ctrl+K` / `Ctrl+P`), keyboard shortcuts, persistent layout & preferences, React `ErrorBoundary`.
2. **Local Model Management (Ollama):** Auto-detects Ollama installation/service, lists installed models with sizes, pulls/deletes models with progress, switches defaults live without restarting, enforces localhost-only endpoints.
3. **Real Filesystem Integration:** Directory tree, expand/collapse, atomic writes, encoding detection/preservation (`utf-8`, `utf-8-sig`, `utf-16-le`, `utf-16-be`, `latin-1`), binary rejection, external modification conflict detection (`409`), filename & content search, ignored build/venv folders.
4. **Real Integrated Terminal:** WebSocket real-time streaming for PowerShell 7, Windows CMD, and Git Bash/Linux Bash; multiple tabs, tracked CWD, exit codes, timeouts, process-tree termination, secret env redaction, CSWSH `Origin` guard.
5. **AI Coding Assistant (Chat):** Streaming responses, Markdown + Monaco-tokenized XSS-safe code blocks, copy button, multi-file attachments, transparent context preview, conversation history.
6. **Autonomous AI Agent (`ASK` / `PLAN` / `AGENT` Modes):**
   - 12 real workspace tools (`list_directory`, `read_file`, `write_file`, `create_file`, `edit_file`, `delete_file`, `search_files`, `search_code`, `execute_terminal`, `execute_python`, `inspect_git`, `run_tests`).
   - Structured text-based tool-call parsing & strict argument validation (works with compatible local models without relying exclusively on native function calling).
   - **ASK** (strict read-only), **PLAN** (structured plan + user approval gate before edits), **AGENT** (autonomous loop with Pause/Resume/Cancel, max iterations, proposed diffs, and live telemetry).
7. **Project Indexing & Persistent Memory:** Incremental Tree-sitter symbol extraction (Python/JS/TS), language/framework/dependency/config detection, searchable index, SQLite-backed project memory (`Settings → Index & Memory`) automatically injected into agent runs.
8. **Git Integration, Checkpoints & AI Code Review:** Status, staged/unstaged diffs, stage/unstage, commit, history, confirmed revert, automatic pre-mutation checkpoints (Git refs or recursive snapshots), inline diff preview, and AI code review.
9. **Advanced Debugging & Multi-Environment Testing:** Framework detection & real execution for **Python (`pytest`, `unittest`)**, **JavaScript (`npm`/Vitest/Jest/Mocha)**, **TypeScript (`tsc --noEmit`)**, **PHP (`php -l`, `phpunit`)**, and **MySQL-compatible SQL** (offline static validator + optional `mysql` CLI). Clickable failure locations in the Bottom Panel (`Test Results`), located source files, AI failure diagnosis, and `RESOLVED`/`STILL FAILING` verification across re-runs.
10. **Security & Reliability Hardening:** Path traversal / URL-encoded / ADS / Windows reserved name / symlink-escape blocking, expanded shell & Python risk classification, locked destructive-operation confirmation invariant, configurable policy & kill switches (`Settings → Security & Backups`), automatic external file backups with confirmed restore, concurrency guard for mutating agent runs, mid-tool subprocess cancellation, session recovery (`interrupted` status after restart), SQLite `WAL` + `busy_timeout` + `PRAGMA integrity_check`, rotating logs (`data/logs/`), and global exception handler.
11. **Tauri 2 Desktop Packaging:** Multi-resolution icons (`PNG` + 6-frame `ICO`), Windows (`msi`, `nsis` with Desktop & Start Menu shortcuts) and Linux (`appimage`, `deb`, `rpm`) configs, standalone `run_server.py` + PyInstaller sidecar spec, Rust backend lifecycle manager with persistent `startup.json`, fast `/api/health/live` polling, and graceful `POST /api/system/shutdown`. **No LLM weights are bundled.**

## Folder Structure

```text
offline-ai-ide/
├── config/                    # default.json & backend.env.example
├── scripts/                   # setup/start scripts, icon generator, package-windows.ps1, package-linux.sh
├── docs/DESKTOP_PACKAGING.md  # Tauri 2 build & separate Ollama installation guide
├── backend/
│   ├── run_server.py          # Standalone loopback backend entrypoint (used by Tauri sidecar)
│   ├── offline_ai_ide_backend.spec
│   ├── requirements*.txt
│   ├── app/
│   │   ├── api/               # health, system, models, chat, fs, terminal, agent, intelligence, git, testing, security
│   │   ├── agent/             # orchestrator, tools, parser, prompts, context, plan, risk, assistant
│   │   ├── models/            # base, catalog, ollama, manager
│   │   ├── indexing/          # symbols (Tree-sitter), detector, search, indexer, memory
│   │   ├── security/          # policy, audit, backups, logging_setup
│   │   ├── tools/             # filesystem/, terminal/, git/, testing/
│   │   └── db/                # SQLite wrapper & schema (v2)
│   └── tests/                 # 12 automated test modules (unit + E2E)
├── frontend/                  # React 19, TypeScript 5.9, Vite 6, Tailwind v4, Monaco Editor
└── src-tauri/                 # Tauri 2 shell, backend lifecycle manager, icons, platform configs
```

## Install & Run on Another PC

### What to Copy First (Keep It Small)

Copy the `offline-ai-ide` folder (USB drive, zip, or Git), **excluding** these generated folders:
- `backend\.venv\`
- `frontend\node_modules\`
- `frontend\dist\`
- `data\` *(skip for a fresh database/history; keep to carry over settings, memory, and backups)*
- `.pytest_cache\`

### Option A: Quick Install & Run (Recommended on Windows)

No Rust or C++ Build Tools required.

1. **Install prerequisites** on the target PC:
   - Python **3.11+** (check **"Add Python to PATH"**)
   - Node.js **20+** (includes `npm`)
   - Git
2. **Run setup** inside `offline-ai-ide\`:
   ```powershell
   .\scripts\setup-windows.ps1
   ```
   *(Or double-click `scripts\setup-windows.bat`.)*
3. **Launch the IDE:**
   ```powershell
   .\scripts\start-dev.ps1
   ```
4. Open `http://127.0.0.1:5173` in a browser.

> If PowerShell blocks `.ps1` scripts, run once:
> ```powershell
> Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
> ```

### Option B: Standalone Desktop Installer (Tauri 2)

Build the installer **once** on a PC with Rust + C++ Build Tools, then copy just the installer to any other PC (no Python/Node needed on the target PC).

**Windows (on the build PC):**
```powershell
winget install Rustlang.Rustup
winget install Microsoft.VisualStudio.2022.BuildTools --override "--quiet --wait --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended"
# Reopen PowerShell, then run:
.\scripts\package-windows.ps1
```
Copy either generated installer to the target PC and run it:
- `src-tauri\target\release\bundle\nsis\Offline AI IDE_0.1.0_x64-setup.exe` *(creates Desktop & Start Menu shortcuts)*
- `src-tauri\target\release\bundle\msi\Offline AI IDE_0.1.0_x64_en-US.msi`

**Linux:**
Run `./scripts/package-linux.sh` *(requires Rust + WebKitGTK dev libraries — see [docs/DESKTOP_PACKAGING.md](docs/DESKTOP_PACKAGING.md))*, then install the generated `.deb`, `.rpm`, or `.AppImage`.

### Installing Ollama & Models Separately (Required for AI Features)

LLM weights are **not** bundled with the IDE. Install Ollama and pull a model on the target PC while online once:

```powershell
# Windows
winget install Ollama.Ollama
ollama serve
ollama pull qwen2.5-coder:7b
# For 8-16 GB RAM without a dedicated GPU, use a smaller model:
ollama pull qwen2.5-coder:3b
ollama pull qwen2.5-coder:1.5b
```

```bash
# Linux
curl -fsSL https://ollama.com/install.sh | sh
ollama serve
ollama pull qwen2.5-coder:7b
```

**Transferring to an air-gapped (zero-internet) PC:**
After running `ollama pull` on an online PC, install Ollama on the offline PC and copy Ollama's models directory to the same path on the offline PC:
- Windows: `%USERPROFILE%\.ollama\models`
- Linux: `~/.ollama/models`

### First Launch Checklist

1. Open **Offline AI IDE** (via Desktop shortcut or `http://127.0.0.1:5173`).
2. Confirm the top-right status badge is green (**healthy** — all 10 backend modules ready at `GET /api/health`).
3. Go to **Settings → Models (Ollama)**, verify Ollama is **Running**, and choose your default coding model.
4. Click **Open Local Folder…** to open any project and start coding offline.

See [docs/DESKTOP_PACKAGING.md](docs/DESKTOP_PACKAGING.md) for full packaging and startup configuration details (`startup.json`, persistent user-data paths, and graceful shutdown).

## Testing

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v

cd ..\frontend
npm run typecheck
npm run build
```

## Known Limitations

- **Ollama not bundled / not installed on build host:** AI chat, agent runs, code review, and failure diagnosis require a running local Ollama instance on `http://127.0.0.1:11434`. E2E AI tests use a loopback HTTP stub when Ollama is absent.
- **Native Tauri installer compilation:** Compiling `.msi` / NSIS `.exe` requires **Rust (`rustup`)** and **Visual Studio C++ Build Tools** (not pre-installed on this host).
- **Optional CLI tools:** `phpunit`, `mysql`/`mariadb`, `sqlite3`, and `ripgrep` (`rg`) are optional and gracefully fall back (`php -l`, offline MySQL-compatible static SQL validator, Python code search) or report `unavailable` when absent.
- **OS-level kernel sandboxing:** Workspace containment is enforced at the application layer (path validation, env redaction, process-tree kills, approval policies, WebSocket origin checks) rather than OS containers/AppContainer.
- **Monaco bundle size:** Local offline bundling of Monaco workers emits Vite's chunk-size warning (>500 kB); no external CDN is used.
