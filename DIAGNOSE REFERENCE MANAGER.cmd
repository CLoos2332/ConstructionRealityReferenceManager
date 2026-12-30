@echo off
setlocal
cd /d "%~dp0"
title Construction Reality - Offline Diagnostics
where py >nul 2>nul
if %errorlevel% EQU 0 (
  py -3 -m crrm.diagnostics
) else (
  python -m crrm.diagnostics
)
echo.
pause
