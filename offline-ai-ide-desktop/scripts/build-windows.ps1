<#
.SYNOPSIS
  Builds the standalone Windows NSIS (.exe) installer for Offline AI IDE (Tauri 2)
  including the PyInstaller hardware-detection backend sidecar.
#>
$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
$BackendDir = Join-Path $Root "backend"
$BinDir = Join-Path $Root "src-tauri\binaries"
$VenvPy = Join-Path $BackendDir ".venv\Scripts\python.exe"

# Refresh PATH so freshly installed Rust/Cargo and VS Build Tools are visible
$env:Path = [System.Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path", "User")
$CargoBin = Join-Path $env:USERPROFILE ".cargo\bin"
if (Test-Path $CargoBin) {
    $env:Path = "$CargoBin;$env:Path"
}

Push-Location $Root

Write-Host "==> Checking toolchain..." -ForegroundColor Cyan
foreach ($tool in @("node", "npm", "rustc", "cargo")) {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {
        throw "Missing required tool: $tool"
    }
}

Write-Host "==> Generating application icons..." -ForegroundColor Cyan
& $VenvPy (Join-Path $PSScriptRoot "generate_icons.py")

Write-Host "==> Building PyInstaller hardware backend sidecar..." -ForegroundColor Cyan
Push-Location $BackendDir
& $VenvPy -m PyInstaller --noconfirm --clean offline_ai_ide_hw_backend.spec
Pop-Location

$BuiltSidecar = Join-Path $BackendDir "dist\offline-ai-ide-hw-backend.exe"
if (-not (Test-Path $BuiltSidecar)) {
    throw "Sidecar executable missing: $BuiltSidecar"
}
New-Item -ItemType Directory -Force -Path $BinDir | Out-Null
$TargetTriple = (rustc -vV | Select-String "host:" | ForEach-Object { $_.ToString().Split(":")[1].Trim() })
$SidecarDest = Join-Path $BinDir "offline-ai-ide-hw-backend-$TargetTriple.exe"
Copy-Item -Force $BuiltSidecar $SidecarDest
Write-Host "    Copied sidecar to $SidecarDest"

Write-Host "==> Type-checking and building frontend..." -ForegroundColor Cyan
npm run typecheck
npm run build

Write-Host "==> Building Windows NSIS installer via Tauri 2..." -ForegroundColor Cyan
npx tauri build --bundles nsis
if ($LASTEXITCODE -ne 0) {
    throw "tauri build failed with exit code $LASTEXITCODE"
}

$Installer = Get-ChildItem (Join-Path $Root "src-tauri\target\release\bundle\nsis") -Filter "*.exe" -ErrorAction SilentlyContinue | Select-Object -First 1
if ($Installer) {
    Write-Host ""
    Write-Host "Installer built successfully:" -ForegroundColor Green
    Write-Host "  $($Installer.FullName)" -ForegroundColor Yellow
} else {
    throw "NSIS installer .exe was not found in src-tauri\target\release\bundle\nsis"
}

Pop-Location
