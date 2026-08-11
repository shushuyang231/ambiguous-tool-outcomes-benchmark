[CmdletBinding()]
param([switch]$ConfirmDirectFormalAmendment)

$ErrorActionPreference = "Stop"
if (-not $ConfirmDirectFormalAmendment) { throw "Re-run with -ConfirmDirectFormalAmendment after reviewing Phase 40 output." }
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $ProjectRoot
$Python = @(
    (Join-Path $ProjectRoot ".venv\Scripts\python.exe"),
    "C:\Users\Sun\AppData\Local\Programs\Python\Python311\python.exe"
) | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
if (-not $Python) { throw "No usable Python 3.11 interpreter found." }
$env:PYTHONPATH = ((Resolve-Path "src").Path + [IO.Path]::PathSeparator + $ProjectRoot)
$env:PYTHONDONTWRITEBYTECODE = "1"

Write-Host "[1/2] Create direct-Qwen formal amendment commitment"
& $Python tools\create_sqj_v14_direct_formal_commitment.py --confirm "I_HAVE_REVIEWED_AND_COMMIT_THE_DIRECT_SQJ_V1_4_QWEN_FORMAL_RUN"
if ($LASTEXITCODE -ne 0) { throw "Direct-formal commitment creation failed." }

Write-Host "[2/2] Audit direct-formal commitment"
& $Python tools\audit_sqj_v14_direct_formal_commitment.py
if ($LASTEXITCODE -ne 0) { throw "Direct-formal commitment audit failed." }
