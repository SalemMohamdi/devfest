# One-time setup on Windows. Run from the repo root:
#   powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

Write-Host "1/4 Python virtual env (.venv, Python 3.11)"
if (-not (Test-Path ".venv")) { py -3.11 -m venv .venv }
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

Write-Host "2/4 .env file"
if (-not (Test-Path ".env")) { Copy-Item ".env.example" ".env"; Write-Host "   created .env from .env.example (ask the team for the shared values)" }

Write-Host "3/4 Frontend packages"
if (Test-Path "frontend\package.json") { Push-Location frontend; npm install; Pop-Location }
else { Write-Host "   frontend\package.json not there yet (M3 creates it) - skipped" }

Write-Host "4/4 Check"
.\.venv\Scripts\python.exe scripts\check_env.py

Write-Host "Done. Activate with:  .\.venv\Scripts\Activate.ps1"
