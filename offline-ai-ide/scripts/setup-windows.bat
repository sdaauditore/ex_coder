@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup-windows.ps1"
if errorlevel 1 (
    echo.
    echo Setup failed with exit code %errorlevel%.
    exit /b %errorlevel%
)
