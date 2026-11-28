@echo off
setlocal
call "%~dp0run_counter.bat" --calibrate
exit /b %errorlevel%
