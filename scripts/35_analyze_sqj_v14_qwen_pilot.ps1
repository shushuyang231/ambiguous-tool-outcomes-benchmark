[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $ProjectRoot
$Python = (Resolve-Path ".venv\Scripts\python.exe").Path
$env:PYTHONPATH = ((Resolve-Path "src").Path + [IO.Path]::PathSeparator + $ProjectRoot)
$env:PYTHONDONTWRITEBYTECODE = "1"

Write-Host "This analysis makes 0 model API calls, reads no API key, and does not authorize formal inference."
& $Python tools\analyze_sqj_v14_qwen_pilot.py
if ($LASTEXITCODE -ne 0) { throw "Qwen pilot analysis returned NO-GO." }
