[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $ProjectRoot
$Python = (Resolve-Path ".venv\Scripts\python.exe").Path
$env:PYTHONPATH = ((Resolve-Path "src").Path + [IO.Path]::PathSeparator + $ProjectRoot)
$env:PYTHONDONTWRITEBYTECODE = "1"

Write-Host "[1/3] Safety declaration"
Write-Host "This Qwen-pilot integration gate uses fake HTTP, makes 0 model calls, reads no real key, and costs CNY 0."

Write-Host "[2/3] Frozen parent and full unit tests"
& $Python tools\audit_sqj_v14_freeze.py --output-dir "runs\sqj_v14_freeze_audit"
if ($LASTEXITCODE -ne 0) { throw "Frozen parent audit failed." }
& $Python -m unittest discover -s tests -v
if ($LASTEXITCODE -ne 0) { throw "Unit tests failed." }

Write-Host "[3/3] Fake prefix, deterministic resume, and budget gate"
& $Python tools\sqj_v14_qwen_pilot_offline_probe.py --output-dir "runs\sqj_v14_qwen_pilot_offline"
if ($LASTEXITCODE -ne 0) { throw "Offline Qwen pilot gate failed." }
