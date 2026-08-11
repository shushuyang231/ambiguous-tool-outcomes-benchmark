[CmdletBinding()]
param(
    [switch]$ConfirmNetworkAndResourcePackUse,
    [switch]$ConfirmStableNetworkPath
)

$ErrorActionPreference = "Stop"
if (-not $ConfirmNetworkAndResourcePackUse -or -not $ConfirmStableNetworkPath) {
    throw "This makes a small live qwen-plus call. Re-run with both confirmation switches after closing unstable VPN/proxy software."
}
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $ProjectRoot
$Python = (Resolve-Path ".venv\Scripts\python.exe").Path
$env:PYTHONPATH = ((Resolve-Path "src").Path + [IO.Path]::PathSeparator + $ProjectRoot)
$env:PYTHONDONTWRITEBYTECODE = "1"

Write-Host "[1/4] Re-check frozen protocol"
& $Python tools\audit_sqj_v14_freeze.py --output-dir "runs\sqj_v14_freeze_audit"
if ($LASTEXITCODE -ne 0) { throw "Frozen protocol audit failed before network use." }

Write-Host "[2/4] Re-check smoke-only execution commitment"
& $Python tools\audit_sqj_v14_smoke_commitment.py
if ($LASTEXITCODE -ne 0) { throw "Smoke commitment audit failed before network use." }

$ExistingCredential = [Environment]::GetEnvironmentVariable("DASHSCOPE_API_KEY", "Process")
$TemporaryCredentialSet = $false
$Bstr = [IntPtr]::Zero
if ([string]::IsNullOrWhiteSpace($ExistingCredential)) {
    $SecureCredential = Read-Host "Enter DASHSCOPE_API_KEY (hidden; never written to disk)" -AsSecureString
    $Bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($SecureCredential)
    $PlainCredential = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($Bstr)
    [Environment]::SetEnvironmentVariable("DASHSCOPE_API_KEY", $PlainCredential, "Process")
    $PlainCredential = $null
    $TemporaryCredentialSet = $true
}

try {
    Write-Host "[3/4] Live non-confirmatory qwen-plus smoke"
    Write-Host "Hard caps: 1 pair, 8 HTTP attempts, 40,000 tokens. Pilot/formal remain prohibited."
    & $Python tools\authenticated_smoke_sqj_v14.py `
        --confirm "I_APPROVE_SQJ_V1_4_QWEN_AUTHENTICATED_SMOKE_ONLY"
    $SmokeExit = $LASTEXITCODE

    Write-Host "[4/4] Read-only persisted-result audit"
    & $Python tools\audit_authenticated_smoke_sqj_v14.py
    $AuditExit = $LASTEXITCODE

    if ($SmokeExit -ne 0 -or $AuditExit -ne 0) {
        throw "Qwen smoke or integrity audit returned NO-GO. Keep all evidence and do not rerun before review."
    }
}
finally {
    if ($TemporaryCredentialSet) {
        [Environment]::SetEnvironmentVariable("DASHSCOPE_API_KEY", $null, "Process")
    }
    if ($Bstr -ne [IntPtr]::Zero) {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($Bstr)
    }
}

Write-Host "STOP HERE. Verify in Alibaba Cloud billing that qwen-plus tokens used the resource package. Do not start pilot yet."
