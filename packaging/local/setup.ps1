# One-time setup on Windows, no admin rights needed. Double-click setup.cmd, which runs this.
# It installs Python 3.12 and the app's pinned packages into your user profile, checks the
# install and loads the synthetic test data. Needs internet the first time.
# Written for Windows PowerShell 5.1, which every Windows 10 and 11 laptop has.
$ErrorActionPreference = 'Stop'
$PSDefaultParameterValues['Out-File:Encoding'] = 'utf8'  # the log in UTF-8, not UTF-16
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Here
New-Item -ItemType Directory -Force -Path (Join-Path $Here 'logs') | Out-Null
$Log = Join-Path $Here 'logs\setup.log'
$Venv = Join-Path $env:LOCALAPPDATA 'AdjudicationTest\venv'
$Uv = Join-Path $Here 'bin\windows\uv.exe'
$Python = Join-Path $Venv 'Scripts\python.exe'

function Fail($Message) {
    Write-Host ''
    Write-Host "PROBLEM: $Message" -ForegroundColor Red
    Write-Host 'Setup did not finish. Send the file logs\setup.log with your report.'
    exit 1
}

function Run-Logged($Exe, [string[]]$Arguments) {
    # Output goes to the log; the exit code decides. Native errors never stop the script here.
    $ErrorActionPreference = 'Continue'
    & $Exe @Arguments *>> $Log
    return $LASTEXITCODE
}

"Adjudication test build: setup $(Get-Date -Format s)" | Out-File -Append -Encoding utf8 $Log
Write-Host 'Adjudication test build: setup'

if ($env:PROCESSOR_ARCHITECTURE -ne 'AMD64' -and $env:PROCESSOR_ARCHITEW6432 -ne 'AMD64') {
    Write-Host "Note: this PC reports $($env:PROCESSOR_ARCHITECTURE); the build is for x64 PCs." -ForegroundColor Yellow
}
if (-not (Test-Path $Uv)) { Fail "bin\windows\uv.exe is missing: extract the whole zip again." }

# Files from a downloaded zip carry an internet mark that can block them; clear it here only.
try { Get-ChildItem -Path $Here -Recurse -File | Unblock-File } catch { }

$env:UV_PROJECT_ENVIRONMENT = $Venv
$env:UV_PYTHON_PREFERENCE = 'only-managed'  # uv's own Python 3.12, not one already installed
$env:UV_NO_PROGRESS = '1'

Write-Host "1/3 Installing Python 3.12 and the app's packages (a few minutes, about 700 MB) ..."
$code = Run-Logged $Uv @('sync', '--project', 'app', '--frozen', '--no-dev', '--no-install-project')
if ($code -ne 0) {
    Get-Content $Log -Tail 15
    Fail 'installing the packages failed. Check the internet connection (github.com and pypi.org must be reachable), then run setup again.'
}

Write-Host '2/3 Checking the install ...'
$code = Run-Logged $Python @('app\launcher.py', 'check')
Get-Content $Log -Tail 4
if ($code -ne 0) { Fail 'the install check failed.' }

Write-Host '3/3 Loading the synthetic test data ...'
$code = Run-Logged $Python @('app\launcher.py', 'seed')
Get-Content $Log -Tail 2
if ($code -ne 0) { Fail 'loading the test data failed.' }

Write-Host ''
Write-Host 'Setup finished. To start the app, double-click start.cmd in this folder.' -ForegroundColor Green
exit 0
