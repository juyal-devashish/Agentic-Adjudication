@echo off
rem One-time setup on Windows: double-click this file. No admin rights needed.
rem It runs setup.ps1 for this window only, whatever the PC's script policy.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1"
echo.
pause
