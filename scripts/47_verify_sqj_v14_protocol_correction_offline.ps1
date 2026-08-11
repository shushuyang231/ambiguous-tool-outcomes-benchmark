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

Write-Host "[1/4] Safety declaration"
Write-Host "This verification makes 0 model API calls, reads no API keys, and makes no network request."

Write-Host "[2/4] Parent frozen-design and transport-amendment audits"
& $Python tools\audit_sqj_v14_freeze.py
if ($LASTEXITCODE -ne 0) { throw "Parent frozen-design audit failed." }
& $Python tools\audit_sqj_v14_transport_retry_commitment.py
if ($LASTEXITCODE -ne 0) { throw "Transport-retry commitment audit failed." }

Write-Host "[3/4] Full offline unit suite"
& $Python -m unittest discover -s tests -v
if ($LASTEXITCODE -ne 0) { throw "Offline unit tests failed." }

Write-Host "[4/4] Protocol-correction boundary and commitment audit"
& $Python tools\audit_sqj_v14_protocol_correction.py
if ($LASTEXITCODE -ne 0) { throw "Protocol-correction audit failed." }

Write-Host "Offline protocol-correction verification finished. No API request was sent."
