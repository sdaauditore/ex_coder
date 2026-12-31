# Desktop Packaging Guide (Tauri 2)

Offline AI IDE packages as a standalone desktop app using **Tauri 2** with an embedded Python FastAPI backend sidecar. **Large LLM weights are intentionally excluded from the installer.**

## Features Included in the Packaged App

- **Windows installers:** NSIS (`.exe`, creates Desktop & Start Menu shortcuts, `currentUser` install mode) and WiX (`.msi`).
- **Linux packages:** `AppImage`, `.deb`, and `.rpm` (with standard `.desktop` launcher entry).
- **Application icons:** Real multi-resolution PNG (`32x32`, `128x128`, `256x256`, `512x512`) and multi-frame Windows ICO (`16–256px`).
- **Automatic backend lifecycle:** Starts the bundled `offline-ai-ide-backend` sidecar automatically (no separate terminal needed), hides console windows on Windows, polls `GET /api/health` until ready, and attaches if a healthy local backend is already running.
- **Graceful shutdown:** On app exit, calls `POST /api/system/shutdown` (closing active terminal sessions + flushing SQLite WAL checkpoint), waits up to 5s, and terminates the child process if still running.
- **Persistent startup settings & data:** Stored in the OS user-data directory (never inside read-only `Program Files`):
  - Windows: `%APPDATA%\com.local.offline-ai-ide\startup.json` and `\data\offline_ai_ide.db`
  - Linux: `~/.local/share/com.local.offline-ai-ide/startup.json` and `/data/offline_ai_ide.db`
  - Desktop shell logs: `<data>/logs/desktop-shell.log`

### Default `startup.json`

```json
{
  "host": "127.0.0.1",
  "port": 8000,
  "autoStartBackend": true,
  "autoCheckOllama": true,
  "ollamaBaseUrl": "http://127.0.0.1:11434",
  "offlineMode": true,
  "logLevel": "INFO",
  "createDesktopShortcut": true
}
```

## Prerequisites for Building Installers

### Windows
1. **Rust & Cargo (MSVC toolchain):**
   ```powershell
   winget install Rustlang.Rustup
   ```
2. **Visual Studio C++ Build Tools:**
   ```powershell
   winget install Microsoft.VisualStudio.2022.BuildTools --override "--quiet --wait --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended"
   ```
3. **WebView2 Runtime** (pre-installed on Windows 11; installer includes bootstrapper fallback).
4. Build the installers:
   ```powershell
   .\scripts\package-windows.ps1
   ```
   Output:
   - `src-tauri/target/release/bundle/nsis/Offline AI IDE_0.1.0_x64-setup.exe`
   - `src-tauri/target/release/bundle/msi/Offline AI IDE_0.1.0_x64_en-US.msi`

### Linux
1. Install system dependencies (Debian/Ubuntu example):
   ```bash
   sudo apt update
   sudo apt install -y libwebkit2gtk-4.1-dev build-essential curl wget file libxdo-dev libssl-dev libayatana-appindicator3-dev librsvg2-dev patchelf
   ```
2. Install Rust (`https://rustup.rs/`) and run:
   ```bash
   chmod +x scripts/package-linux.sh
   ./scripts/package-linux.sh
   ```
   Output: `src-tauri/target/release/bundle/{appimage,deb,rpm}/`

## Installing Ollama & Downloading Models Separately

No LLM weights are bundled in the installer to keep downloads small and allow choosing models suited to your RAM/GPU.

### Windows
```powershell
winget install Ollama.Ollama
# Start Ollama (if not already running as a tray app)
ollama serve
# Download a coding model (choose size based on RAM/VRAM)
ollama pull qwen2.5-coder:7b
# Or lighter model for 8-16 GB RAM without discrete GPU:
ollama pull qwen2.5-coder:1.5b
ollama pull qwen2.5-coder:3b
```

### Linux
```bash
curl -fsSL https://ollama.com/install.sh | sh
ollama serve
ollama pull qwen2.5-coder:7b
# Or lighter model for CPU-only systems:
ollama pull qwen2.5-coder:3b
```

### Verify Connection Inside Offline AI IDE
1. Launch **Offline AI IDE** from your Desktop shortcut or Start Menu / Applications menu.
2. Open **Settings → Models (Ollama)**.
3. Confirm status shows **Ollama Running** at `http://127.0.0.1:11434`.
4. Select your default coding model from the detected local models list.
5. Note: If Ollama is not installed yet, the IDE still launches normally for editing, terminal, Git, indexing, and testing; AI features report the offline connection status cleanly.
