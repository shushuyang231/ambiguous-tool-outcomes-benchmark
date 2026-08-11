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
Write-Host "This Phase 8 design gate makes 0 model API calls, reads no API keys, and uses no network or Docker."

Write-Host "[2/3] Unit tests"
& $Python -m unittest discover -s tests -v
if ($LASTEXITCODE -ne 0) { throw "Unit tests failed." }

Write-Host "[3/3] Task-family diversity and leakage gates"
& $Python tools\ambiguous_task_family_probe.py `
    --public "data\public\ambiguous_outcomes\templates.jsonl" `
    --gold "data\gold\ambiguous_outcomes\hidden_pairs.jsonl" `
    --output-dir "runs\ambiguous_task_family_probe"
if ($LASTEXITCODE -ne 0) { throw "The Phase 8 task-family gate failed." }

Write-Host "Phase 8 finished. Copy the output from [2/3] through the final JSON line into the chat."
Write-Host "The JSON line is output, not a PowerShell command."
