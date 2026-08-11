[CmdletBinding()]
param([switch]$ConfirmSmokeCommitment)

$ErrorActionPreference = "Stop"
if (-not $ConfirmSmokeCommitment) {
    throw "Re-run with -ConfirmSmokeCommitment after reviewing Phase 28 output."
}
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $ProjectRoot
$Python = (Resolve-Path ".venv\Scripts\python.exe").Path
$env:PYTHONPATH = ((Resolve-Path "src").Path + [IO.Path]::PathSeparator + $ProjectRoot)
$env:PYTHONDONTWRITEBYTECODE = "1"

Write-Host "[1/2] Create immutable Qwen-smoke execution commitment"
Write-Host "This step makes 0 API calls, reads no keys, and authorizes neither pilot nor formal inference."
& $Python tools\create_sqj_v14_smoke_commitment.py `
    --confirm "I_HAVE_REVIEWED_AND_COMMIT_THE_SQJ_V1_4_QWEN_SMOKE"
if ($LASTEXITCODE -ne 0) { throw "Smoke commitment creation failed." }

Write-Host "[2/2] Audit smoke execution commitment"
& $Python tools\audit_sqj_v14_smoke_commitment.py
if ($LASTEXITCODE -ne 0) { throw "Smoke commitment audit failed." }
