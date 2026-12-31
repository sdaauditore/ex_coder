$ErrorActionPreference = "Stop"

$StartBackend = Join-Path $PSScriptRoot "start-backend.ps1"
$StartFrontend = Join-Path $PSScriptRoot "start-frontend.ps1"

$ShellExe = if (Get-Command "pwsh.exe" -ErrorAction SilentlyContinue) { "pwsh.exe" } else { "powershell.exe" }
Write-Host "Launching backend and frontend in separate $ShellExe windows..." -ForegroundColor Cyan
Start-Process -FilePath $ShellExe -ArgumentList "-NoExit", "-ExecutionPolicy", "Bypass", "-File", $StartBackend
Start-Process -FilePath $ShellExe -ArgumentList "-NoExit", "-ExecutionPolicy", "Bypass", "-File", $StartFrontend
