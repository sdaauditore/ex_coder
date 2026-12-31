<#
.SYNOPSIS
  Packages Offline AI IDE as a standalone Windows desktop application (MSI + NSIS installer) using Tauri 2.
  Does NOT bundle LLM weights; Ollama and models are installed separately by the user.
#>
$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
$BackendDir = Join-Path $Root "backend"
$FrontendDir = Join-Path $Root "frontend"
$TauriDir = Join-Path $Root "src-tauri"
$BinDir = Join-Path $TauriDir "binaries"
$VenvPython = Join-Path $BackendDir ".venv\Scripts\python.exe"

Write-Host "==> Checking prerequisites..." -ForegroundColor Cyan
$missing = @()
if (-not (Get-Command rustc -ErrorAction SilentlyContinue)) { $missing += "Rust (https://rustup.rs/)" }
if (-not (Get-Command cargo -ErrorAction SilentlyContinue)) { $missing += "Cargo (https://rustup.rs/)" }
if (-not (Get-Command cl -ErrorAction SilentlyContinue)) {
    $vswhere = "C:\Program Files (x86)\Microsoft Visual Studio\Installer\vswhere.exe"
    if (-not (Test-Path $vswhere)) {
        $missing += "Visual Studio C++ Build Tools (Desktop development with C++)"
    }
}
if (-not (Test-Path $VenvPython)) { $missing += "Backend venv ($VenvPython)" }
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { $missing += "Node.js / npm" }

if ($missing.Count -gt 0) {
    Write-Host "ERROR: Missing required build tools:" -ForegroundColor Red
    $missing | ForEach-Object { Write-Host "  - $_" -ForegroundColor Yellow }
    Write-Host ""
    Write-Host "Install commands (run in an elevated terminal if needed):" -ForegroundColor Cyan
    Write-Host "  winget install Rustlang.Rustup"
    Write-Host "  winget install Microsoft.VisualStudio.2022.BuildTools --override `"--quiet --wait --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended`""
    exit 1
}

Write-Host "==> Generating application icons..." -ForegroundColor Cyan
& $VenvPython (Join-Path $PSScriptRoot "generate_icons.py")

Write-Host "==> Ensuring PyInstaller is installed in backend venv..." -ForegroundColor Cyan
& $VenvPython -m pip show pyinstaller *> $null
if ($LASTEXITCODE -ne 0) {
    & $VenvPython -m pip install pyinstaller
}

Write-Host "==> Building standalone backend sidecar (no LLM weights bundled)..." -ForegroundColor Cyan
Push-Location $BackendDir
& $VenvPython -m PyInstaller --noconfirm --clean offline_ai_ide_backend.spec
Pop-Location

$BuiltExe = Join-Path $BackendDir "dist\offline-ai-ide-backend.exe"
if (-not (Test-Path $BuiltExe)) {
    throw "Backend sidecar build failed: $BuiltExe not found."
}

New-Item -ItemType Directory -Force -Path $BinDir | Out-Null
$TargetTriple = (rustc -vV | Select-String "host:" | ForEach-Object { $_.ToString().Split(":")[1].Trim() })
$SidecarDest = Join-Path $BinDir "offline-ai-ide-backend-$TargetTriple.exe"
Copy-Item -Force $BuiltExe $SidecarDest
Write-Host "    Sidecar copied to $SidecarDest"

Write-Host "==> Building frontend production bundle for Tauri..." -ForegroundColor Cyan
$env:VITE_API_BASE_URL = "http://127.0.0.1:8000"
npm --prefix $FrontendDir run build

Write-Host "==> Installing/checking Tauri CLI v2..." -ForegroundColor Cyan
if (-not (Get-Command cargo-tauri -ErrorAction SilentlyContinue)) {
    cargo install tauri-cli --version "^2" --locked
}

Write-Host "==> Building Windows MSI & NSIS installers via Tauri 2..." -ForegroundColor Cyan
Push-Location $TauriDir
cargo tauri build --config tauri.windows.conf.json
Pop-Location

Write-Host ""
Write-Host "==> Packaging complete!" -ForegroundColor Green
Write-Host "Installers: $TauriDir\target\release\bundle\{msi,nsis}\"
Write-Host "Note: Ollama and LLM weights are NOT bundled. Install Ollama separately:"
Write-Host "  winget install Ollama.Ollama"
Write-Host "  ollama pull qwen2.5-coder:7b"
