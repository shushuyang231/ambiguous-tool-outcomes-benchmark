[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $ProjectRoot

if (-not (Test-Path -LiteralPath ".venv\Scripts\python.exe")) {
    throw "Project virtual environment is missing. Run .\scripts\01_bootstrap.ps1 -InstallPython first."
}

$Git = Get-Command git -ErrorAction SilentlyContinue
if ($null -eq $Git) {
    throw "Git is required for this public-data probe. Install Git for Windows, then rerun."
}

$Python = (Resolve-Path ".venv\Scripts\python.exe").Path
$ExternalRoot = Join-Path $ProjectRoot "data\external"
$RepoPath = Join-Path $ExternalRoot "swebench-experiments"
$ResultsPath = Join-Path $RepoPath "evaluation\verified"
$SourceUrl = "https://github.com/SWE-bench/experiments.git"

Write-Host "[1/4] Safety declaration"
Write-Host "This exploratory gate makes 0 model API calls, reads no API keys, and runs no Docker containers."
Write-Host "The only possible network operation is a public, sparse GitHub clone."

Write-Host "[2/4] Public result acquisition"
if (-not (Test-Path -LiteralPath (Join-Path $RepoPath ".git"))) {
    New-Item -ItemType Directory -Force -Path $ExternalRoot | Out-Null
    & $Git.Source clone --depth 1 --filter=blob:none --no-checkout $SourceUrl $RepoPath
    if ($LASTEXITCODE -ne 0) {
        throw "Could not clone the public SWE-bench experiments repository."
    }
}

$SafeRepoPath = $RepoPath.Replace("\", "/")
$ExistingResults = @(
    Get-ChildItem -LiteralPath $ResultsPath -Recurse -Filter "results.json" `
        -ErrorAction SilentlyContinue
)
if ($ExistingResults.Count -eq 0) {
    & $Git.Source -c "safe.directory=$SafeRepoPath" -C $RepoPath `
        sparse-checkout init --no-cone
    if ($LASTEXITCODE -ne 0) { throw "Could not initialize sparse checkout." }

    & $Git.Source -c "safe.directory=$SafeRepoPath" -C $RepoPath `
        sparse-checkout set --no-cone `
        "/README.md" `
        "/LICENSE" `
        "/evaluation/verified/*/metadata.yaml" `
        "/evaluation/verified/*/metadata.yml" `
        "/evaluation/verified/*/results/results.json"
    if ($LASTEXITCODE -ne 0) { throw "Could not select public result files." }

    & $Git.Source -c "safe.directory=$SafeRepoPath" -C $RepoPath checkout HEAD
    if ($LASTEXITCODE -ne 0) { throw "Could not materialize public result files." }
}

$Commit = & $Git.Source -c "safe.directory=$SafeRepoPath" -C $RepoPath rev-parse HEAD
if ($LASTEXITCODE -ne 0) { throw "Could not read the source commit." }
$ResultCount = @(
    Get-ChildItem -LiteralPath $ResultsPath -Recurse -Filter "results.json"
).Count
Write-Host "Source commit: $Commit"
Write-Host "Local result files: $ResultCount"

Write-Host "[3/4] Unit tests"
$env:PYTHONPATH = (Resolve-Path "src").Path
$env:PYTHONDONTWRITEBYTECODE = "1"
& $Python -m unittest discover -s tests -v
if ($LASTEXITCODE -ne 0) { throw "Unit tests failed." }

Write-Host "[4/4] Data and inference gates"
& $Python tools\swebench_data_probe.py `
    --repo-root $RepoPath `
    --output-dir "runs\swebench_probe"
if ($LASTEXITCODE -ne 0) { throw "The public-data probe could not be completed." }

Write-Host "Probe finished. A scientific NO-GO is a valid result, not a software error."
Write-Host "Copy the output from [3/4] through the final JSON line into the chat."
Write-Host "Do not paste the JSON line back into PowerShell; it is output, not a command."
