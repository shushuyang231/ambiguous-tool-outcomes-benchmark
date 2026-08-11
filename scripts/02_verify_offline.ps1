[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $ProjectRoot
. (Join-Path $PSScriptRoot "_resolve_project_python.ps1")
$Python = Find-ProjectPython -ProjectRoot $ProjectRoot
if (-not $Python) { throw "No usable Python 3.11 or 3.12 interpreter found." }
$env:PYTHONPATH = ((Resolve-Path "src").Path + [IO.Path]::PathSeparator + $ProjectRoot)
$env:PYTHONDONTWRITEBYTECODE = "1"

Write-Host "[1/4] Unit tests"
& $Python -m unittest discover -s tests -v
if ($LASTEXITCODE -ne 0) { throw "Unit tests failed." }

Write-Host "[2/4] Protocol and leakage audit"
& $Python tools\protocol_audit.py --config configs\dry_run.toml
if ($LASTEXITCODE -ne 0) { throw "Protocol audit failed." }

Write-Host "[3/4] First offline fake-response run"
& $Python -m validator_coverage dry-run --config configs\dry_run.toml
if ($LASTEXITCODE -ne 0) { throw "First offline run failed." }

Write-Host "[4/4] Resume verification; provider_calls_this_run must be 0"
& $Python -m validator_coverage dry-run --config configs\dry_run.toml
if ($LASTEXITCODE -ne 0) { throw "Resume verification failed." }

Write-Host "Offline verification finished. Do not enter API keys or run the freeze tool. Send the complete output from [1/4] onward to your research advisor."
