@echo off
setlocal
cd /d "%~dp0"
set "BASE="
where py >nul 2>&1 && set "BASE=py -3.12"
if not defined BASE if exist "%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe" set BASE="%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if not defined BASE set "BASE=python"
if not exist ".venv\Scripts\python.exe" %BASE% -m venv .venv
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto fail
pause
exit /b 0
:fail
echo Setup failed. Install Python 3.12 and check your internet connection.
pause
exit /b 1
