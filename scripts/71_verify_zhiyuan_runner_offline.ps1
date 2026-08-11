[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
Set-Location (Resolve-Path (Join-Path $PSScriptRoot ".."))
. .\scripts\_resolve_project_python.ps1
$Python = Find-ProjectPython -ProjectRoot (Get-Location).Path
if (-not $Python) { throw "No usable Python 3.11-3.12 interpreter found." }

$env:PYTHONPATH = "$(Get-Location);$(Join-Path (Get-Location).Path 'src')"
Write-Host "This runner verification uses fake HTTP only; no API key is read and no network request is sent."
& $Python tools\run_zhiyuan_smoke.py `
    --confirm I_APPROVE_SQJ_V1_4_ZHIYUAN_TECHNICAL_SMOKE `
    --offline
if ($LASTEXITCODE -ne 0) { throw "Zhiyuan fake smoke failed." }

& $Python tools\run_zhiyuan_formal_offline.py `
    --confirm I_APPROVE_SQJ_V1_4_ZHIYUAN_FORMAL_INFERENCE `
    --offline `
    --max-pairs 72
if ($LASTEXITCODE -ne 0) { throw "Zhiyuan fake formal block failed." }
Write-Host "Offline Zhiyuan runner integration passed; live smoke is still not authorized by this script."
