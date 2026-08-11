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
Write-Host "This verification makes 0 model API calls, reads no API keys, and makes no network request."

Write-Host "[2/3] Frozen Kimi-to-GLM substitution commitment audit"
& $Python tools\audit_sqj_v14_glm_deepseek_commitment.py
if ($LASTEXITCODE -ne 0) { throw "GLM/DeepSeek commitment audit failed." }

Write-Host "[3/3] Focused fake-HTTP tests"
& $Python -m unittest discover -s tests -p "test_sqj_v14_glm_deepseek_replication.py" -v
if ($LASTEXITCODE -ne 0) { throw "GLM/DeepSeek offline tests failed." }

Write-Host "Offline verification finished. No API request was sent."
