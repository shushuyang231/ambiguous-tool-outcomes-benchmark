[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $ProjectRoot

if (-not (Test-Path -LiteralPath ".venv\Scripts\python.exe")) {
    throw "Project virtual environment is missing. Run .\scripts\01_bootstrap.ps1 first."
}

$Python = (Resolve-Path ".venv\Scripts\python.exe").Path
$env:PYTHONPATH = ((Resolve-Path "src").Path + [IO.Path]::PathSeparator + $ProjectRoot)
$env:PYTHONDONTWRITEBYTECODE = "1"

Write-Host "[1/3] Safety declaration"
Write-Host "This SQJ v1.4 design gate makes 0 model API calls, reads no API keys, and makes no network request."

Write-Host "[2/3] Unit tests"
& $Python -m unittest discover -s tests -v
if ($LASTEXITCODE -ne 0) { throw "Unit tests failed." }

Write-Host "[3/3] Software-engineering task, provenance, precision, and budget gate"
& $Python tools\sqj_v14_design_probe.py --output-dir "runs\sqj_v14_design_probe"
if ($LASTEXITCODE -ne 0) { throw "SQJ v1.4 design gate failed." }

Write-Host "Design verification finished. v1.4 inference remains prohibited until runner integration and protocol freeze."
