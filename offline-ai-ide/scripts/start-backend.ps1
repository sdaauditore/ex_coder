$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$BackendDir = Join-Path $ProjectRoot "backend"
$VenvPython = Join-Path $BackendDir ".venv\Scripts\python.exe"

if (-not (Test-Path $VenvPython)) {
    throw "Backend virtual environment not found at $VenvPython. Run .\scripts\setup-windows.ps1 first."
}

Set-Location $BackendDir
Write-Host "Starting Offline AI IDE FastAPI backend on http://127.0.0.1:8000 ..." -ForegroundColor Cyan
& $VenvPython -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
