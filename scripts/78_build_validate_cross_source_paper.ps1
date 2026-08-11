[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $ProjectRoot

Write-Host "[1/5] Safety declaration"
Write-Host "This workflow makes 0 model API calls, reads no API keys, and makes no network request."

. (Join-Path $PSScriptRoot "_resolve_project_python.ps1")
$Python = Find-ProjectPython -ProjectRoot $ProjectRoot
if (-not $Python) { throw "No usable Python 3.11 or 3.12 interpreter found." }
$env:PYTHONPATH = ((Resolve-Path "src").Path + [IO.Path]::PathSeparator + $ProjectRoot)
$env:PYTHONDONTWRITEBYTECODE = "1"

Write-Host "[2/5] Cross-source synthesis tests"
& $Python -m unittest tests.test_sqj_v14_cross_source_synthesis -v
if ($LASTEXITCODE -ne 0) { throw "Cross-source synthesis tests failed." }

Write-Host "[3/5] Rebuild non-pooled paper evidence table"
& $Python tools\build_sqj_v14_paper_evidence_table.py
if ($LASTEXITCODE -ne 0) { throw "Paper evidence-table build failed." }

Write-Host "[4/5] Audit draft numbers, evidence roles, citations, and source hashes"
& $Python tools\validate_sqj_v14_paper_draft.py
if ($LASTEXITCODE -ne 0) { throw "Paper draft audit failed." }

Write-Host "[5/5] Rebuild figures and audit the SQJ submission package"
& (Join-Path $PSScriptRoot "68_build_and_validate_sqj_submission_offline.ps1")
if ($LASTEXITCODE -ne 0) { throw "SQJ submission build or audit failed." }

Write-Host "Cross-source paper integration finished offline. No API request was sent."
