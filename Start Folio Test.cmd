@echo off
setlocal
cd /d "%~dp0"
title Folio - Test profile
"runtime\python.exe" -B "app\folio.py" --test-profile
if errorlevel 1 pause
