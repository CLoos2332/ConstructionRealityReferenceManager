@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0desktop\create_shortcut.ps1"
if errorlevel 1 (
  echo.
  echo Shortcut setup failed. Confirm the app was fully extracted first.
  pause
)
