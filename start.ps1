param(
    [ValidateRange(1,65535)][int]$Port = 8000,
    [switch]$SkipInstall
)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

function Assert-Exit([string]$Step) {
    if ($LASTEXITCODE -ne 0) { throw "$Step failed (exit $LASTEXITCODE)." }
}
$Python = $null
if (Get-Command py -ErrorAction SilentlyContinue) {
    $Candidate = & py -3.12 -c "import sys; print(sys.executable)" 2>$null
    if ($LASTEXITCODE -eq 0) { $Python = $Candidate }
}
if (-not $Python -and (Get-Command python -ErrorAction SilentlyContinue)) {
    $Candidate = & python -c "import sys; assert sys.version_info[:2] == (3,12); print(sys.executable)" 2>$null
    if ($LASTEXITCODE -eq 0) { $Python = $Candidate }
}
if (-not $Python) { throw 'Install Python 3.12 for Windows, then run this script again.' }

$VenvPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path $VenvPython)) {
    & $Python -m venv .venv
    Assert-Exit 'Virtual environment creation'
}
& $VenvPython -c "import sys; assert sys.version_info[:2] == (3,12)"
Assert-Exit 'Virtual environment Python version check'

if (-not $SkipInstall) {
    Write-Host 'Installing locked runtime dependencies...'
    & $VenvPython -m pip install --disable-pip-version-check --require-hashes -r requirements.lock.txt
    Assert-Exit 'Dependency installation'
}
if (-not (Test-Path .env)) {
    & $VenvPython scripts/init_env.py
    Assert-Exit 'Environment initialization'
}
& $VenvPython -c "import uvicorn, fastapi, frontend"
Assert-Exit 'Dependency verification'
Write-Host ""
Write-Host "MedGuard AI: http://127.0.0.1:$Port/workspace" -ForegroundColor Cyan
Write-Host 'Copy the API key VALUE from your local .env file into the dashboard.'
Write-Host 'Leave this window open. Press Ctrl+C to stop.'
& $VenvPython -m uvicorn app.main:app --host 127.0.0.1 --port $Port
Assert-Exit 'API server'
