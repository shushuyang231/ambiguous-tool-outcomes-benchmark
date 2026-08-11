[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $ProjectRoot
$Python = (Resolve-Path ".venv\Scripts\python.exe").Path
$env:PYTHONPATH = ((Resolve-Path "src").Path + [IO.Path]::PathSeparator + $ProjectRoot)
$env:PYTHONDONTWRITEBYTECODE = "1"

Write-Host "[1/3] Safety declaration"
Write-Host "This smoke integration gate uses fake HTTP, reads no real API key, makes no network request, and costs CNY 0."

Write-Host "[2/3] Frozen-parent and unit-test regression"
& $Python tools\audit_sqj_v14_freeze.py --output-dir "runs\sqj_v14_freeze_audit"
if ($LASTEXITCODE -ne 0) { throw "Frozen v1.4 parent audit failed." }
& $Python -m unittest discover -s tests -v
if ($LASTEXITCODE -ne 0) { throw "Unit tests failed." }

Write-Host "[3/3] Fake authenticated-smoke integration"
& $Python tools\sqj_v14_smoke_offline_probe.py --output-dir "runs\sqj_v14_smoke_offline"
if ($LASTEXITCODE -ne 0) { throw "Offline authenticated-smoke gate failed." }

Write-Host "Offline smoke integration passed. No model request was sent."
