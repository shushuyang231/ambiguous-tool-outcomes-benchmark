[CmdletBinding()]
param(
    [ValidateRange(1,756)] [int]$MaxPairs = 334,
    [switch]$ConfirmNetworkAndResourcePackUse
)

$ErrorActionPreference = "Stop"
if (-not $ConfirmNetworkAndResourcePackUse) {
    throw "-ConfirmNetworkAndResourcePackUse is required for formal API inference."
}
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $ProjectRoot
$Python = @(
    (Join-Path $ProjectRoot ".venv\Scripts\python.exe"),
    "C:\Users\Sun\AppData\Local\Programs\Python\Python311\python.exe"
) | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
if (-not $Python) { throw "No usable Python 3.11 interpreter found." }
$env:PYTHONPATH = ((Resolve-Path "src").Path + [IO.Path]::PathSeparator + $ProjectRoot)
$env:PYTHONDONTWRITEBYTECODE = "1"

Write-Host "[1/3] Audit frozen protocol correction before network use"
& $Python tools\audit_sqj_v14_protocol_correction.py
if ($LASTEXITCODE -ne 0) { throw "Protocol-correction audit failed before network use." }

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
    Write-Host "[2/3] Continue next frozen prefix (maximum $MaxPairs pairs; complete multi-tool outputs are scored, never retried)"
    & $Python tools\run_sqj_v14_qwen_formal_protocol_aware.py `
        --max-pairs $MaxPairs `
        --confirm "I_APPROVE_SQJ_V1_4_QWEN_PROTOCOL_AWARE_CONTINUATION"
    $FormalExit = $LASTEXITCODE

    Write-Host "[3/3] Offline protocol-aware formal analysis"
    & $Python tools\analyze_sqj_v14_qwen_formal_protocol_aware.py
    $AnalysisExit = $LASTEXITCODE
}
finally {
    if ($TemporaryCredentialSet) {
        [Environment]::SetEnvironmentVariable("DASHSCOPE_API_KEY", $null, "Process")
    }
    if ($Bstr -ne [IntPtr]::Zero) {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($Bstr)
    }
}

if ($FormalExit -ne 0 -or $AnalysisExit -ne 0) {
    throw "Protocol-aware formal run or analysis requested review; all rows were retained."
}
