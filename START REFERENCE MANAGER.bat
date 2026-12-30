@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title Construction Reality Reference Manager
set "CRRM_PYTHON="
if exist "%~dp0runtime\python.exe" (
 set "CRRM_PYTHON=%~dp0runtime\python.exe"
 goto start
)
where py >nul 2>&1
if not errorlevel 1 (
 py -3 -c "import sqlite3, http.server; import sys; assert sys.version_info >= (3,11)" >nul 2>&1
 if not errorlevel 1 (
  echo [OK] Python 3.11+ launcher found.
  py -3 "%~dp0run.py"
  goto finish
 )
)
where python >nul 2>&1
if not errorlevel 1 (
 python -c "import sqlite3, http.server; import sys; assert sys.version_info >= (3,11)" >nul 2>&1
 if not errorlevel 1 (
  echo [OK] Python 3.11+ found.
  python "%~dp0run.py"
  goto finish
 )
)
echo.
echo ============================================================
echo  Python 3.11 or newer is required for this source ZIP release.
echo  Your Unreal project has NOT been accessed or changed.
echo ============================================================
echo.
echo Install Python for Windows from: https://www.python.org/downloads/windows/
echo Your Python launcher 'py' works without changing PATH. Re-run this file after installing Python 3.11+.
echo.
echo Optional: GitHub Actions can build a standalone Windows EXE.
echo See docs\WINDOWS_BUILD_AND_CODEX_HANDOFF.md.
echo.
pause
exit /b 1
:start
"%CRRM_PYTHON%" "%~dp0run.py"
:finish
echo.
echo Reference Manager stopped. The Research Library remains on disk.
echo.
pause
