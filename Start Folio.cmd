@echo off
setlocal
cd /d "%~dp0"
title Folio - Mail
if not exist "runtime\python.exe" goto missing
if not exist "app\folio.py" goto missing
"runtime\python.exe" -B "app\folio.py"
if errorlevel 1 pause
exit /b
:missing
echo Please extract the entire Folio ZIP to a folder, then run Start Folio.cmd.
pause
