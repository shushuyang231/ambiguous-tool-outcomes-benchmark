[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $ProjectRoot
$Python = (Resolve-Path ".venv\Scripts\python.exe").Path
$env:PYTHONPATH = ((Resolve-Path "src").Path + [IO.Path]::PathSeparator + $ProjectRoot)
$env:PYTHONDONTWRITEBYTECODE = "1"

Write-Host "[1/3] Safety declaration"
Write-Host "This analysis dry run uses fake HTTP, makes 0 model API calls, reads no real API keys, and uses no network or Docker."

Write-Host "[2/3] Unit tests"
& $Python -m unittest discover -s tests -v
if ($LASTEXITCODE -ne 0) { throw "Unit tests failed." }

Write-Host "[3/3] Full fake-pilot BEOSR, contrast, bootstrap, failure, order, and Go/No-Go analysis"
& $Python tools\pilot_analysis_dry_run.py --output-dir "runs\pilot_analysis_dry_run"
if ($LASTEXITCODE -ne 0) { throw "Pilot analysis dry run failed." }

Write-Host "Pilot analysis dry run finished. No request was sent."

