[CmdletBinding()]
param(
    [ValidateRange(1,9)] [int]$MaxPairs = 9,
    [switch]$ConfirmNetworkAndResourcePackUse,
    [switch]$ConfirmStableNetworkPath
)

$ErrorActionPreference = "Stop"
if (-not $ConfirmNetworkAndResourcePackUse -or -not $ConfirmStableNetworkPath) { throw "Both confirmation switches are required for a direct formal prefix." }
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $ProjectRoot
$Python = @(
    (Join-Path $ProjectRoot ".venv\Scripts\python.exe"),
    "C:\Users\Sun\AppData\Local\Programs\Python\Python311\python.exe"
) | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
if (-not $Python) { throw "No usable Python 3.11 interpreter found." }
$env:PYTHONPATH = ((Resolve-Path "src").Path + [IO.Path]::PathSeparator + $ProjectRoot)
$env:PYTHONDONTWRITEBYTECODE = "1"

Write-Host "[1/3] Audit direct-formal commitment"
& $Python tools\audit_sqj_v14_direct_formal_commitment.py
if ($LASTEXITCODE -ne 0) { throw "Direct-formal commitment failed before network use." }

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
    Write-Host "[2/3] Run next direct formal Qwen prefix (maximum $MaxPairs pairs)"
    & $Python tools\run_sqj_v14_qwen_formal.py --max-pairs $MaxPairs --confirm "I_APPROVE_NEXT_DIRECT_SQJ_V1_4_QWEN_FORMAL_PREFIX"
    $FormalExit = $LASTEXITCODE
    Write-Host "[3/3] Offline progress analysis"
    & $Python tools\analyze_sqj_v14_qwen_formal.py
    $AnalysisExit = $LASTEXITCODE
    if ($FormalExit -ne 0 -or $AnalysisExit -ne 0) { throw "Direct formal prefix or analysis returned NO-GO; retain all rows and stop." }
}
finally {
    if ($TemporaryCredentialSet) { [Environment]::SetEnvironmentVariable("DASHSCOPE_API_KEY", $null, "Process") }
    if ($Bstr -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($Bstr) }
}
