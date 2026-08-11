[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $ProjectRoot
$Python = (Resolve-Path ".venv\Scripts\python.exe").Path
$env:PYTHONPATH = ((Resolve-Path "src").Path + [IO.Path]::PathSeparator + $ProjectRoot)
$env:PYTHONDONTWRITEBYTECODE = "1"

Write-Host "[1/2] Safety declaration"
Write-Host "This analysis reads the pilot ledger, makes 0 model API calls, reads no API keys, and uses no network."

Write-Host "[2/2] Frozen pilot completeness, provenance, BEOSR, bootstrap, and Go/No-Go"
& $Python tools\analyze_live_pilot.py --output-dir "runs\pilot_gate"
if ($LASTEXITCODE -ne 0) { throw "Pilot is incomplete or failed a frozen gate. Do not authorize the formal run." }

