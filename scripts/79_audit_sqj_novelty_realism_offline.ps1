param()

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $ProjectRoot
. (Join-Path $PSScriptRoot "_resolve_project_python.ps1")
$Python = Find-ProjectPython -ProjectRoot $ProjectRoot
$env:PYTHONPATH = (Join-Path $ProjectRoot "src")

Write-Host "This audit makes 0 model API calls, reads no API keys, and makes no network request."
Write-Host "[1/3] External-validity audit tests"
& $Python -m unittest tests.test_sqj_v14_external_validity_audit -v
if ($LASTEXITCODE -ne 0) { throw "External-validity audit tests failed." }

Write-Host "[2/3] Machine-check context, topology, and mechanism boundaries"
& $Python tools\audit_sqj_v14_external_validity.py
if ($LASTEXITCODE -ne 0) { throw "External-validity audit failed." }

Write-Host "[3/3] Rebuild and validate the cross-source paper package"
& (Join-Path $PSScriptRoot "78_build_validate_cross_source_paper.ps1")
if ($LASTEXITCODE -ne 0) { throw "Paper package validation failed." }

Write-Host "Novelty/realism package audit finished without model inference."
