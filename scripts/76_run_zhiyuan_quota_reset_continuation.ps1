[CmdletBinding()]
param(
    [int]$QwenMaxPairs = 36,
    [int]$InitialCooldownSeconds = 70,
    [switch]$ConfirmNetworkAndZhiyuanContinuation,
    [switch]$ConfirmStableNetworkPath
)

$ErrorActionPreference = "Stop"
if (-not $ConfirmNetworkAndZhiyuanContinuation -or -not $ConfirmStableNetworkPath) {
    throw "This authorizes one frozen MiniMax infrastructure repair and then the frozen Qwen block. Re-run with both confirmation switches after reviewing the offline audit."
}
if ($QwenMaxPairs -lt 1 -or $QwenMaxPairs -gt 36) { throw "-QwenMaxPairs must be between 1 and 36." }
if ($InitialCooldownSeconds -lt 0 -or $InitialCooldownSeconds -gt 3600) { throw "-InitialCooldownSeconds must be between 0 and 3600." }

$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $ProjectRoot
. (Join-Path $PSScriptRoot "_resolve_project_python.ps1")
$Python = Find-ProjectPython -ProjectRoot $ProjectRoot
if (-not $Python) { throw "No usable Python 3.11-3.12 interpreter found." }
$env:PYTHONPATH = ((Resolve-Path "src").Path + [IO.Path]::PathSeparator + $ProjectRoot)
$env:PYTHONDONTWRITEBYTECODE = "1"

Write-Host "[1/3] Offline continuation audit; no API calls"
& $Python tools\audit_zhiyuan_quota_reset_continuation.py
if ($LASTEXITCODE -ne 0) { throw "Continuation audit failed; no API key was read and no inference was sent." }

Write-Host "[2/3] Human freeze"
Write-Host "Authorized scope: exactly one retained MiniMax HTTP-429 infrastructure pair, then up to $QwenMaxPairs frozen Qwen pairs. Completed pairs are never resampled."
Write-Host "Initial local cooldown: $InitialCooldownSeconds seconds; this is a wait only and consumes no tokens."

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
    Write-Host "[3/3] Run quota-reset continuation; source repair plus Qwen prefix"
    & $Python tools\run_zhiyuan_quota_reset_continuation.py `
        --confirm I_APPROVE_SQJ_V1_4_ZHIYUAN_QUOTA_RESET_CONTINUATION `
        --qwen-max-pairs $QwenMaxPairs `
        --initial-cooldown-seconds $InitialCooldownSeconds
    $ContinuationExit = $LASTEXITCODE
}
finally {
    if ($TemporaryCredentialSet) {
        [Environment]::SetEnvironmentVariable($CredentialName, $null, "Process")
    }
    if ($Bstr -ne [IntPtr]::Zero) {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($Bstr)
    }
}

if ($ContinuationExit -ne 0) {
    throw "Continuation stopped; retain all rows and inspect runs\sqj_v14\zhiyuan_addition_sjtu_live\formal\quota_reset_continuation\progress.json."
}
Write-Host "Continuation completed; run the offline analysis command next."
