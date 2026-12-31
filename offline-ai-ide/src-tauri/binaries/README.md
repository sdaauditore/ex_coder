# Tauri Sidecar Binaries

`scripts/package-windows.ps1` and `scripts/package-linux.sh` place the PyInstaller-built backend executable here using Tauri's target-triple naming convention:

- Windows: `offline-ai-ide-backend-x86_64-pc-windows-msvc.exe`
- Linux: `offline-ai-ide-backend-x86_64-unknown-linux-gnu`

Do NOT commit compiled binaries or LLM weights into this directory.
