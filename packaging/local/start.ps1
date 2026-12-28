# Start the app on Windows. Double-click start.cmd, which runs this. Keep the window open.
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Here
$Python = Join-Path $env:LOCALAPPDATA 'AdjudicationTest\venv\Scripts\python.exe'
if (-not (Test-Path $Python)) {
    Write-Host 'PROBLEM: the app is not installed yet. Run setup.cmd first (see README-TESTERS.md).' -ForegroundColor Red
    exit 1
}
& $Python 'app\launcher.py' 'start'
exit $LASTEXITCODE
