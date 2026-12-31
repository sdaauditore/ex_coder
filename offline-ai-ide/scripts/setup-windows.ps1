# Offline AI IDE - Windows Environment Setup Script
# Run from PowerShell: .\scripts\setup-windows.ps1

$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$BackendDir = Join-Path $ProjectRoot "backend"
$FrontendDir = Join-Path $ProjectRoot "frontend"
$VenvDir = Join-Path $BackendDir ".venv"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"

Write-Host "=== Offline AI IDE: Windows Setup ===" -ForegroundColor Cyan
Write-Host "Project root: $ProjectRoot"

# 1. Verify required tools
foreach ($tool in @("python", "node", "npm", "git")) {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {
        throw "Required tool '$tool' was not found on PATH. Please install it and re-run."
    }
}

# 2. Optional check for Rust/Cargo (required only to compile the Tauri desktop app)
if (-not (Get-Command "cargo" -ErrorAction SilentlyContinue)) {
    Write-Warning "Rust/Cargo is not installed. Web dev mode works now; install Rust (https://rustup.rs) and MSVC Build Tools before building the Tauri desktop binary."
}

# 3. Copy .env templates if missing
$RootEnvExample = Join-Path $ProjectRoot ".env.example"
$RootEnv = Join-Path $ProjectRoot ".env"
if ((Test-Path $RootEnvExample) -and (-not (Test-Path $RootEnv))) {
    Copy-Item $RootEnvExample $RootEnv
    Write-Host "Created .env from .env.example"
}

# 4. Create Python virtual environment and install backend dependencies
if (-not (Test-Path $VenvPython)) {
    Write-Host "Creating Python virtual environment at $VenvDir..." -ForegroundColor Cyan
    python -m venv $VenvDir
}

Write-Host "Installing Python backend dependencies..." -ForegroundColor Cyan
& $VenvPython -m pip install --upgrade pip
& $VenvPython -m pip install -r (Join-Path $BackendDir "requirements-dev.txt")

# 5. Install frontend dependencies
Write-Host "Installing frontend npm dependencies..." -ForegroundColor Cyan
Push-Location $FrontendDir
try {
    npm install
} finally {
    Pop-Location
}

Write-Host ""
Write-Host "Setup complete!" -ForegroundColor Green
Write-Host "Start backend:  .\scripts\start-backend.ps1"
Write-Host "Start frontend: .\scripts\start-frontend.ps1"
Write-Host "Start both:     .\scripts\start-dev.ps1"
