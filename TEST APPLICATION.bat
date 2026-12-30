@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title Construction Reality - automated test suite
where py >nul 2>&1
if not errorlevel 1 (
 py -3 -m unittest discover -s tests -v
 goto done
)
where python >nul 2>&1
if not errorlevel 1 (
 python -m unittest discover -s tests -v
 goto done
)
echo Python 3.10+ is required to run tests.
:done
echo.
pause
