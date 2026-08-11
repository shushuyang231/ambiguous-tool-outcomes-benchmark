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

Write-Host "[1/5] Safety declaration"
Write-Host "This post-acquisition validation makes 0 model API calls, reads no API keys, and makes no network request."

Write-Host "[2/5] Audit the frozen post-acquisition validation commitment"
& $Python tools\audit_sqj_v14_replication_posthoc_validation.py
if ($LASTEXITCODE -ne 0) { throw "Frozen validation commitment audit failed." }

Write-Host "[3/5] Focused offline tests"
& $Python -m unittest -v tests.test_sqj_v14_replication_posthoc_validation
if ($LASTEXITCODE -ne 0) { throw "Focused replication validation tests failed." }

Write-Host "[4/5] Independent data-quality and sensitivity analysis"
& $Python tools\validate_sqj_v14_replication_results.py
if ($LASTEXITCODE -ne 0) { throw "Replication data are not ready to cite." }

Write-Host "[5/5] Build the bounded, source-hashed paper evidence table"
& $Python tools\build_sqj_v14_formal_evidence_summary.py
if ($LASTEXITCODE -ne 0) { throw "Formal evidence table could not be built." }

Write-Host "Offline replication validation finished. No API key or model call was used."
