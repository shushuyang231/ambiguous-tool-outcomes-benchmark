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

Write-Host "[1/4] Safety declaration"
Write-Host "This v1.4 integration gate makes 0 model API calls, reads no real API keys, and makes no network request."

Write-Host "[2/4] Full regression and v1.4 unit tests"
& $Python -m unittest discover -s tests -v
if ($LASTEXITCODE -ne 0) { throw "Unit tests failed." }

Write-Host "[3/4] Re-check design after runner integration"
& $Python tools\sqj_v14_design_probe.py --output-dir "runs\sqj_v14_design_probe"
if ($LASTEXITCODE -ne 0) { throw "SQJ v1.4 design re-check failed." }

Write-Host "[4/4] Budgeted runner, shared ledger, resume, and deterministic schedule gate"
& $Python tools\sqj_v14_runner_integration_probe.py --output-dir "runs\sqj_v14_runner_integration"
if ($LASTEXITCODE -ne 0) { throw "SQJ v1.4 runner integration gate failed." }

Write-Host "Integration verification finished. No network request was sent; v1.4 remains unfrozen and inference remains prohibited."
