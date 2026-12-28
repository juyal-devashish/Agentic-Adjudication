@echo off
rem Start the app on Windows: double-click this file. Keep this window open while you test.
rem It clears the "downloaded from the internet" mark from this folder's files first, as setup does.
set "ADJUD_HERE=%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "Get-ChildItem -LiteralPath $env:ADJUD_HERE -Recurse -File | Unblock-File"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1"
if errorlevel 1 (
  echo.
  echo The app stopped.
  pause
)
