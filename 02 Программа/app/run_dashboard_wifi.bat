@echo off
setlocal
cd /d "%~dp0"
".venv\Scripts\python.exe" -B dashboard.py --wifi
if errorlevel 1 pause
