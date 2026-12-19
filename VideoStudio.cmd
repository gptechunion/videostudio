@echo off
cd /d "%~dp0"
powershell.exe -NoProfile -File "%~dp0Start-VideoStudio.ps1"
if errorlevel 1 pause
