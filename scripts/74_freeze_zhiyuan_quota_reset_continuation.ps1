[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $ProjectRoot
. (Join-Path $PSScriptRoot "_resolve_project_python.ps1")
$Python = Find-ProjectPython -ProjectRoot $ProjectRoot
if (-not $Python) { throw "No usable Python 3.11-3.12 interpreter found." }
$env:PYTHONPATH = ((Resolve-Path "src").Path + [IO.Path]::PathSeparator + $ProjectRoot)
$env:PYTHONDONTWRITEBYTECODE = "1"

Write-Host "This continuation freeze makes 0 model API calls, reads no API keys, and makes no network request."
& $Python tools\freeze_zhiyuan_quota_reset_continuation.py
if ($LASTEXITCODE -ne 0) { throw "Quota-reset continuation freeze failed; no network request was sent." }
& $Python tools\audit_zhiyuan_quota_reset_continuation.py
if ($LASTEXITCODE -ne 0) { throw "Quota-reset continuation audit failed; formal inference remains prohibited." }
Write-Host "Continuation is frozen offline. Review the manifest and audit output before human authorization."
