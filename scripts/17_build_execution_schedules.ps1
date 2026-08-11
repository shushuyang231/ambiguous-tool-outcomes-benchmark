[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $ProjectRoot
$Python = (Resolve-Path ".venv\Scripts\python.exe").Path
$env:PYTHONPATH = ((Resolve-Path "src").Path + [IO.Path]::PathSeparator + $ProjectRoot)
$env:PYTHONDONTWRITEBYTECODE = "1"

Write-Host "[1/3] Safety declaration"
Write-Host "This schedule builder makes 0 model API calls, reads no API keys, and uses no network or Docker."

Write-Host "[2/3] Unit tests"
& $Python -m unittest discover -s tests -v
if ($LASTEXITCODE -ne 0) { throw "Unit tests failed." }

Write-Host "[3/3] Deterministic pilot and formal schedule commitment"
& $Python tools\build_execution_schedules.py --output-dir "protocol\execution_schedules_v3"
if ($LASTEXITCODE -ne 0) { throw "Execution schedule gate failed." }

Write-Host "Schedules committed. Existing differing schedules will never be overwritten."
