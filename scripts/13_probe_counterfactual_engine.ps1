[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $ProjectRoot

if (-not (Test-Path -LiteralPath ".venv\Scripts\python.exe")) {
    throw "Project virtual environment is missing. Run .\scripts\01_bootstrap.ps1 -InstallPython first."
}

$Python = (Resolve-Path ".venv\Scripts\python.exe").Path
$env:PYTHONPATH = ((Resolve-Path "src").Path + [IO.Path]::PathSeparator + $ProjectRoot)
$env:PYTHONDONTWRITEBYTECODE = "1"

Write-Host "[1/3] Safety declaration"
Write-Host "This paired counterfactual engine uses a scripted local model, makes 0 model API calls, reads no API keys, and uses no network or Docker."

Write-Host "[2/3] Unit tests"
& $Python -m unittest discover -s tests -v
if ($LASTEXITCODE -ne 0) { throw "Unit tests failed." }

Write-Host "[3/3] Shared-response counterfactual execution gate"
& $Python tools\counterfactual_engine_probe.py --output-dir "runs\counterfactual_engine_probe"
if ($LASTEXITCODE -ne 0) { throw "The counterfactual-engine gate failed." }

Write-Host "Counterfactual engine gate finished. No request was sent."
