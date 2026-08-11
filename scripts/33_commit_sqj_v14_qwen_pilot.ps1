[CmdletBinding()]
param([switch]$ConfirmPilotCommitment)

$ErrorActionPreference = "Stop"
if (-not $ConfirmPilotCommitment) {
    throw "Re-run with -ConfirmPilotCommitment after reviewing Phase 32 output."
}
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $ProjectRoot
$Python = (Resolve-Path ".venv\Scripts\python.exe").Path
$env:PYTHONPATH = ((Resolve-Path "src").Path + [IO.Path]::PathSeparator + $ProjectRoot)
$env:PYTHONDONTWRITEBYTECODE = "1"

Write-Host "[1/2] Create immutable Qwen-only pilot commitment"
& $Python tools\create_sqj_v14_qwen_pilot_commitment.py `
    --confirm "I_HAVE_REVIEWED_AND_COMMIT_THE_SQJ_V1_4_QWEN_PILOT"
if ($LASTEXITCODE -ne 0) { throw "Qwen pilot commitment creation failed." }

Write-Host "[2/2] Audit Qwen pilot commitment"
& $Python tools\audit_sqj_v14_qwen_pilot_commitment.py
if ($LASTEXITCODE -ne 0) { throw "Qwen pilot commitment audit failed." }
