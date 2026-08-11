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

Write-Host "[1/3] Safety declaration"
Write-Host "This verification makes 0 model API calls, reads no API key, and makes no network request."

Write-Host "[2/3] Frozen Token Rhythm exploratory commitment audit"
& $Python tools\audit_sqj_v14_tokenrhythm_commitment.py
if ($LASTEXITCODE -ne 0) { throw "Token Rhythm commitment audit failed." }

Write-Host "[3/3] Fake-HTTP integration, resume, protocol, and analysis tests"
& $Python -m unittest -v `
    tests.test_tokenrhythm_model_discovery `
    tests.test_sqj_v14_tokenrhythm_replication
if ($LASTEXITCODE -ne 0) { throw "Token Rhythm offline integration tests failed." }

Write-Host "Offline verification complete. No network request was sent."
