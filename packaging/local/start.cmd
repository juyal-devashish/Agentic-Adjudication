@echo off
rem Start the app on Windows: double-click this file. Keep this window open while you test.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1"
if errorlevel 1 (
  echo.
  echo The app stopped.
  pause
)
