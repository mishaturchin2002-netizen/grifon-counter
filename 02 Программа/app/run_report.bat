@echo off
setlocal
cd /d "%~dp0"
".venv\Scripts\python.exe" -B -c "from stats import build_report; import os; os.startfile(build_report())"
if errorlevel 1 pause
