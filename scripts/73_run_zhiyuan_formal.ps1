[CmdletBinding()]
param(
    [int]$MaxPairs = 72,
    [switch]$ConfirmNetworkAndZhiyuanFormal,
    [switch]$ConfirmStableNetworkPath
)

$ErrorActionPreference = "Stop"
if (-not $ConfirmNetworkAndZhiyuanFormal -or -not $ConfirmStableNetworkPath) {
    throw "This starts the frozen 72-pair Zhiyuan formal block. Re-run with both confirmation switches after reviewing the smoke report."
}
if ($MaxPairs -lt 1 -or $MaxPairs -gt 72) { throw "-MaxPairs must be between 1 and 72." }

$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $ProjectRoot
. (Join-Path $PSScriptRoot "_resolve_project_python.ps1")
$Python = Find-ProjectPython -ProjectRoot $ProjectRoot
if (-not $Python) { throw "No usable Python 3.11-3.12 interpreter found." }
$env:PYTHONPATH = ((Resolve-Path "src").Path + [IO.Path]::PathSeparator + $ProjectRoot)
$env:PYTHONDONTWRITEBYTECODE = "1"

Write-Host "[1/4] Audit retained authenticated smoke (offline)"
& $Python tools\audit_zhiyuan_smoke.py
if ($LASTEXITCODE -ne 0) { throw "Smoke audit failed; no formal request was sent." }

$CredentialName = "SJTU_ZHIYUAN_API_KEY"
$ExistingCredential = [Environment]::GetEnvironmentVariable($CredentialName, "Process")
$TemporaryCredentialSet = $false
$Bstr = [IntPtr]::Zero
if ([string]::IsNullOrWhiteSpace($ExistingCredential)) {
    $SecureCredential = Read-Host "Enter $CredentialName (hidden; never written to disk)" -AsSecureString
    $Bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($SecureCredential)
    $PlainCredential = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($Bstr)
    [Environment]::SetEnvironmentVariable($CredentialName, $PlainCredential, "Process")
    $PlainCredential = $null
    $TemporaryCredentialSet = $true
}

try {
    Write-Host "[2/4] Run next frozen Zhiyuan formal prefix: $MaxPairs pairs"
    Write-Host "Models: minimax-m2.7 and qwen3.6-27b; no pooling or outcome-based selection."
    & $Python tools\run_zhiyuan_formal_offline.py `
        --max-pairs $MaxPairs `
        --confirm I_APPROVE_SQJ_V1_4_ZHIYUAN_FORMAL_INFERENCE
    $FormalExit = $LASTEXITCODE
}
finally {
    if ($TemporaryCredentialSet) {
        [Environment]::SetEnvironmentVariable($CredentialName, $null, "Process")
    }
    if ($Bstr -ne [IntPtr]::Zero) {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($Bstr)
    }
}
if ($FormalExit -ne 0) { throw "Formal prefix stopped; retain all rows and review the progress report." }

Write-Host "[3/4] Offline formal analysis"
& $Python tools\analyze_zhiyuan_replication.py
$AnalysisExit = $LASTEXITCODE
if ($AnalysisExit -ne 0 -and $MaxPairs -eq 72) {
    throw "Formal acquisition is incomplete or integrity analysis failed; do not resample."
}
if ($AnalysisExit -ne 0) {
    Write-Host "The prefix is incomplete; retain it and continue only with the same frozen schedule."
}

Write-Host "[4/4] Keep the progress and analysis reports. Do not change models or schedules based on interim results."
