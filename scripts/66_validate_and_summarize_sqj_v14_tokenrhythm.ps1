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

Write-Host "[1/4] Safety declaration"
Write-Host "This validation makes 0 model API calls, reads no API key, and makes no network request."

Write-Host "[2/4] Re-run deterministic Token Rhythm analysis"
& $Python tools\analyze_sqj_v14_tokenrhythm_replication.py
if ($LASTEXITCODE -ne 0) { throw "Token Rhythm deterministic analysis failed." }

Write-Host "[3/4] Independently recompute ledger, hashes, retries, and headline metrics"
& $Python tools\validate_sqj_v14_tokenrhythm_results.py
if ($LASTEXITCODE -ne 0) { throw "Token Rhythm result validation failed." }

Write-Host "[4/4] Build the non-pooled paper evidence table"
& $Python tools\build_sqj_v14_paper_evidence_table.py
if ($LASTEXITCODE -ne 0) { throw "Paper evidence table build failed." }

Write-Host "Offline validation and evidence-table build complete."
