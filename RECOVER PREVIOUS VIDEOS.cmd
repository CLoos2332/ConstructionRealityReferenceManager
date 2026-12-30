@echo off
setlocal
cd /d "%~dp0"
title Construction Reality - Offline Video Recovery
where py >nul 2>nul
if %errorlevel% EQU 0 (
  py -3 -m crrm.offline_recovery
) else (
  python -m crrm.offline_recovery
)
echo.
echo Recovery tool finished. Read any messages above before closing.
pause
