[CmdletBinding()]
param(
    [switch]$ConfirmProtocolFreeze
)

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $ProjectRoot

if (-not $ConfirmProtocolFreeze) {
    throw "This creates an immutable protocol commitment. Re-run with -ConfirmProtocolFreeze after reviewing Phase 26 output."
}
if (-not (Test-Path -LiteralPath ".venv\Scripts\python.exe")) {
    throw "Project virtual environment is missing."
}
$Python = (Resolve-Path ".venv\Scripts\python.exe").Path
$env:PYTHONPATH = ((Resolve-Path "src").Path + [IO.Path]::PathSeparator + $ProjectRoot)
$env:PYTHONDONTWRITEBYTECODE = "1"

Write-Host "[1/3] Safety declaration"
Write-Host "This freeze makes 0 model API calls, reads no API keys, and makes no network request."

Write-Host "[2/3] Create immutable schedules and frozen manifest"
& $Python tools\freeze_sqj_v14.py --confirm "I_HAVE_REVIEWED_SQJ_V1_4_AND_FREEZE_IT"
if ($LASTEXITCODE -ne 0) { throw "SQJ v1.4 freeze creation failed." }

Write-Host "[3/3] Independent offline freeze audit"
& $Python tools\audit_sqj_v14_freeze.py --output-dir "runs\sqj_v14_freeze_audit"
if ($LASTEXITCODE -ne 0) { throw "SQJ v1.4 freeze audit failed." }

Write-Host "Freeze finished. Pilot and formal API inference are still prohibited; authenticated smoke integration is next."
