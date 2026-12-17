param([string]$BaseImage = "")
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
function Assert-Exit([string]$Step) {
    if ($LASTEXITCODE -ne 0) { throw "$Step failed (exit $LASTEXITCODE)." }
}
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { throw 'Install and start Docker Desktop.' }
& docker info --format '{{.OSType}}/{{.Architecture}}'
Assert-Exit 'Docker Engine check'
if (-not (Test-Path .env)) {
    if (Get-Command py -ErrorAction SilentlyContinue) { & py -3.12 scripts/init_env.py }
    else { & python scripts/init_env.py }
    Assert-Exit 'Environment initialization'
}
if ($BaseImage) { $env:PYTHON_BASE_IMAGE = $BaseImage }
$Image = $env:PYTHON_BASE_IMAGE
if (-not $Image) {
    $Line = Get-Content .env | Where-Object { $_ -match '^PYTHON_BASE_IMAGE=' } | Select-Object -First 1
    if ($Line) { $Image = ($Line -split '=', 2)[1].Trim().Trim('"').Trim("'") }
}
if (-not $Image) { $Image = 'python:3.12-slim-bookworm' }
$env:PYTHON_BASE_IMAGE = $Image
Write-Host "Testing base image: $Image"
& docker run --rm $Image python --version
if ($LASTEXITCODE -ne 0) {
    throw 'The Python base image cannot execute. Restart Docker Desktop, test an alternative official Python image, or use .\start.ps1 for the Docker-free setup. Existing volumes were not changed.'
}
& docker compose config --quiet
Assert-Exit 'Compose configuration'
& docker compose up --build -d --wait --wait-timeout 240
Assert-Exit 'Compose startup'
& docker compose ps
Write-Host 'Open http://127.0.0.1:8000/workspace'
