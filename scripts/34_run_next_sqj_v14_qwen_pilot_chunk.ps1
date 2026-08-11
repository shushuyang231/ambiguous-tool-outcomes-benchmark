[CmdletBinding()]
param(
    [ValidateRange(1, 9)]
    [int]$MaxPairs = 9,
    [switch]$ConfirmNetworkAndResourcePackUse,
    [switch]$ConfirmStableNetworkPath
)

$ErrorActionPreference = "Stop"
if (-not $ConfirmNetworkAndResourcePackUse -or -not $ConfirmStableNetworkPath) {
    throw "Re-run with both confirmation switches after ensuring a stable network path."
}
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $ProjectRoot
$Python = (Resolve-Path ".venv\Scripts\python.exe").Path
$env:PYTHONPATH = ((Resolve-Path "src").Path + [IO.Path]::PathSeparator + $ProjectRoot)
$env:PYTHONDONTWRITEBYTECODE = "1"

Write-Host "[1/3] Re-check Qwen pilot execution commitment"
& $Python tools\audit_sqj_v14_qwen_pilot_commitment.py
if ($LASTEXITCODE -ne 0) { throw "Pilot commitment audit failed before network use." }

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
    Write-Host "[2/3] Run next immutable schedule prefix (maximum $MaxPairs pairs)"
    & $Python tools\run_sqj_v14_qwen_pilot.py `
        --max-pairs $MaxPairs `
        --confirm "I_APPROVE_NEXT_FROZEN_SQJ_V1_4_QWEN_PILOT_PREFIX"
    $PilotExit = $LASTEXITCODE

    Write-Host "[3/3] Offline progress, validity, and projected-budget analysis"
    & $Python tools\analyze_sqj_v14_qwen_pilot.py
    $AnalysisExit = $LASTEXITCODE

    if ($PilotExit -ne 0 -or $AnalysisExit -ne 0) {
        throw "Pilot prefix or analysis returned NO-GO. Keep all evidence and stop before retry."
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
