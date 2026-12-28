@echo off
rem One-time setup on Windows: double-click this file. No admin rights needed.
rem First it clears the "downloaded from the internet" mark from this folder's files (the same
rem as Properties > Unblock), so Windows does not treat them as unknown files from the web.
rem Then it runs setup.ps1 for this window only, whatever the PC's script policy.
set "ADJUD_HERE=%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "Get-ChildItem -LiteralPath $env:ADJUD_HERE -Recurse -File | Unblock-File"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1"
echo.
pause
