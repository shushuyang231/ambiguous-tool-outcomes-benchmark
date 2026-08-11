[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
Set-Location (Resolve-Path (Join-Path $PSScriptRoot ".."))
. .\scripts\_resolve_project_python.ps1
$Python = Find-ProjectPython -ProjectRoot (Get-Location).Path
if (-not $Python) { throw "No usable Python 3.11-3.12 interpreter found." }

$env:PYTHONPATH = "$(Get-Location);$(Join-Path (Get-Location).Path 'src')"
Write-Host "This amendment freeze makes 0 model API calls, reads no API keys, and makes no network request."
& $Python tools\validate_zhiyuan_addition_proposal.py
if ($LASTEXITCODE -ne 0) { throw "Zhiyuan proposal validation failed." }
& $Python tools\freeze_zhiyuan_addition.py
if ($LASTEXITCODE -ne 0) { throw "Zhiyuan offline freeze failed." }
Write-Host "Frozen schedule and manifest created. Smoke and formal inference remain prohibited."
