$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$FrontendDir = Join-Path $ProjectRoot "frontend"

if (-not (Test-Path (Join-Path $FrontendDir "node_modules"))) {
    throw "Frontend dependencies not installed. Run .\scripts\setup-windows.ps1 first."
}

Set-Location $FrontendDir
Write-Host "Starting Offline AI IDE Vite frontend on http://127.0.0.1:5173 ..." -ForegroundColor Cyan
npm run dev
