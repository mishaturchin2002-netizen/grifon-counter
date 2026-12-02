@echo off
pushd "%~dp0"
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0label.ps1"
if errorlevel 1 pause
popd
