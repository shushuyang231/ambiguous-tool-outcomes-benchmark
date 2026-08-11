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
Write-Host "This live-runner integration test uses fake HTTP, makes 0 model API calls, reads no real API keys, and uses no network or Docker."

Write-Host "[2/3] Unit tests"
& $Python -m unittest discover -s tests -v
if ($LASTEXITCODE -ne 0) { throw "Unit tests failed." }

Write-Host "[3/3] Ledger, retry, ambiguity, redaction, reasoning-history, and resume gate"
& $Python tools\live_runner_offline_probe.py --output-dir "runs\live_runner_offline_probe"
if ($LASTEXITCODE -ne 0) { throw "The offline live-runner gate failed." }

Write-Host "Offline live-runner gate finished. No request was sent."

