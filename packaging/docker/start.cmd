@echo off
rem Start the app on Windows: double-click this file. Docker Desktop must be running.
rem The first time it asks for the Claude API key and saves it in .env in this folder.
setlocal
cd /d "%~dp0"

where docker >nul 2>nul
if errorlevel 1 (
  set "PROBLEM=Docker is not installed. Install Docker Desktop first, see README-TESTERS.md."
  goto fail
)
docker info >nul 2>nul
if errorlevel 1 (
  set "PROBLEM=Docker Desktop is not running. Open Docker Desktop, wait until it says it is running, then try again."
  goto fail
)

if exist .env goto havekey
echo The Claude API key is needed once. It is saved in the file .env in this folder.
set "KEY="
set /p "KEY=Paste the key here and press Enter: "
echo(%KEY%| findstr /r /c:"^sk-ant-[^ ]*$" >nul
if errorlevel 1 (
  set "PROBLEM=That does not look like a Claude API key: it should start with sk-ant-. Run this file again."
  goto fail
)
> .env echo ANTHROPIC_API_KEY=%KEY%
set "KEY="
cls

:havekey
findstr /r /c:"^ANTHROPIC_API_KEY=sk-ant-" .env >nul
if errorlevel 1 (
  set "PROBLEM=The file .env has no Claude API key. Put it after ANTHROPIC_API_KEY= on one line, or delete .env and run this file again."
  goto fail
)

set "PORT=8000"
for /f "tokens=2 delims==" %%p in ('findstr /r /c:"^WEB_PORT=[0-9]" .env') do set "PORT=%%p"
set "URL=http://localhost:%PORT%"

echo Starting the app. The first start builds it and takes several minutes; later starts take seconds.
docker compose up -d --build
if errorlevel 1 (
  set "PROBLEM=The app did not start. Send the text above with your report."
  goto fail
)

echo Waiting for the app to answer at %URL% ...
for /l %%i in (1,1,90) do (
  curl.exe -sf %URL%/api/session/people >nul 2>nul && goto ready
  timeout /t 2 /nobreak >nul
)
set "PROBLEM=The app did not answer at %URL%. Send a screenshot of this window with your report."
goto fail

:ready
echo.
echo The app is running at %URL%
echo Sign in as any person in the list. The password is: demo
echo The app keeps running when you close this window. To stop it, see README-TESTERS.md.
start "" "%URL%"
echo.
pause
exit /b 0

:fail
echo.
echo PROBLEM: %PROBLEM%
echo.
pause
exit /b 1
