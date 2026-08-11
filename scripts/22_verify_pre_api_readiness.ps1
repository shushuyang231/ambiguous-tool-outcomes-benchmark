[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $ProjectRoot
$Python = (Resolve-Path ".venv\Scripts\python.exe").Path
$env:PYTHONPATH = ((Resolve-Path "src").Path + [IO.Path]::PathSeparator + $ProjectRoot)
$env:PYTHONDONTWRITEBYTECODE = "1"

Write-Host "[1/4] Safety declaration"
Write-Host "This final readiness gate makes 0 model API calls, reads no API keys, and uses no network or Docker."

Write-Host "[2/4] Complete unit suite"
& $Python -m unittest discover -s tests -v
if ($LASTEXITCODE -ne 0) { throw "Unit tests failed." }

Write-Host "[3/4] Scientific protocol freeze"
& $Python tools\protocol_freeze_audit.py --output-dir "runs\protocol_freeze_audit"
if ($LASTEXITCODE -ne 0) { throw "Protocol freeze audit failed." }

Write-Host "[4/4] Schedule, live runner, credential wrapper, and analysis commitment"
& $Python tools\execution_commitment_audit.py --output-dir "runs\execution_commitment_audit"
if ($LASTEXITCODE -ne 0) { throw "Execution commitment audit failed." }

Write-Host "PRE-API READY. Stop here unless explicit network/key/cost authorization is given."

