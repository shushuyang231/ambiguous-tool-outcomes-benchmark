[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $ProjectRoot
$Python = @(
    (Join-Path $ProjectRoot ".venv\Scripts\python.exe"),
    "C:\Users\Sun\AppData\Local\Programs\Python\Python311\python.exe"
) | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
if (-not $Python) { throw "No usable Python 3.11 interpreter found." }
$env:PYTHONPATH = ((Resolve-Path "src").Path + [IO.Path]::PathSeparator + $ProjectRoot)
$env:PYTHONDONTWRITEBYTECODE = "1"

Write-Host "[1/3] Safety declaration"
Write-Host "This direct-formal amendment gate uses fake HTTP, makes 0 model calls, and costs CNY 0."

Write-Host "[2/3] Frozen parent and full offline regression"
& $Python tools\audit_sqj_v14_freeze.py --output-dir "runs\sqj_v14_freeze_audit"
if ($LASTEXITCODE -ne 0) { throw "Frozen parent audit failed." }
& $Python -m unittest discover -s tests -v
if ($LASTEXITCODE -ne 0) { throw "Unit tests failed." }

Write-Host "[3/3] Direct-formal fake prefix and resume gate"
& $Python tools\sqj_v14_direct_formal_offline_probe.py --output-dir "runs\sqj_v14_direct_formal_offline"
if ($LASTEXITCODE -ne 0) { throw "Direct-formal offline gate failed." }
