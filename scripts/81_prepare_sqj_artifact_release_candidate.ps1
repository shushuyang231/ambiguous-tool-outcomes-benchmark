[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $ProjectRoot
. (Join-Path $PSScriptRoot "_resolve_project_python.ps1")
$Python = Find-ProjectPython -ProjectRoot $ProjectRoot
if (-not $Python) { throw "No usable project Python interpreter found." }
$env:PYTHONPATH = ((Resolve-Path (Join-Path $ProjectRoot "src")).Path + [IO.Path]::PathSeparator + $ProjectRoot)
$env:PYTHONDONTWRITEBYTECODE = "1"

Write-Host "This private artifact build makes 0 model API calls, reads no API keys, and makes no network request."
Write-Host "[1/3] Export outcome-level evidence without raw model text or request IDs"
& $Python tools\export_sqj_sanitized_pair_outcomes.py
if ($LASTEXITCODE -ne 0) { throw "Sanitized outcome export failed." }

Write-Host "[2/3] Test allowlist and secret fail-closed behavior"
& $Python -m unittest tests.test_sqj_artifact_release_candidate -v
if ($LASTEXITCODE -ne 0) { throw "Artifact release-candidate tests failed." }

Write-Host "[3/3] Build deterministic private artifact ZIP without raw model responses"
& $Python tools\build_sqj_artifact_release_candidate.py
if ($LASTEXITCODE -ne 0) { throw "Artifact release-candidate build failed." }

Write-Host "Private release candidate built. Licenses are fixed; do not publish it without explicit release authorization."
