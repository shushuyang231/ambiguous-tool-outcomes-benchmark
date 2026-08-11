[CmdletBinding()]
param(
    [switch]$ConfirmNetworkAndZhiyuanSmoke,
    [switch]$ConfirmStableNetworkPath
)

$ErrorActionPreference = "Stop"
if (-not $ConfirmNetworkAndZhiyuanSmoke -or -not $ConfirmStableNetworkPath) {
    throw "This makes one non-confirmatory Zhiyuan technical smoke. Re-run with both confirmation switches after the network route is stable. Formal inference remains prohibited."
}

$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $ProjectRoot
. (Join-Path $PSScriptRoot "_resolve_project_python.ps1")
$Python = Find-ProjectPython -ProjectRoot $ProjectRoot
if (-not $Python) { throw "No usable Python 3.11-3.12 interpreter found." }
$env:PYTHONPATH = ((Resolve-Path "src").Path + [IO.Path]::PathSeparator + $ProjectRoot)
$env:PYTHONDONTWRITEBYTECODE = "1"

Write-Host "[1/3] Re-check the immutable Zhiyuan amendment offline"
& $Python tools\freeze_zhiyuan_addition.py
if ($LASTEXITCODE -ne 0) { throw "Zhiyuan amendment freeze audit failed; no network request was sent." }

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
    Write-Host "[2/3] One authenticated non-confirmatory Zhiyuan smoke"
    Write-Host "Model: deepseek-reasoner; one paired C2 task; formal models are not called."
    & $Python tools\run_zhiyuan_smoke.py `
        --confirm I_APPROVE_SQJ_V1_4_ZHIYUAN_TECHNICAL_SMOKE
    $SmokeExit = $LASTEXITCODE
}
finally {
    if ($TemporaryCredentialSet) {
        [Environment]::SetEnvironmentVariable($CredentialName, $null, "Process")
    }
    if ($Bstr -ne [IntPtr]::Zero) {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($Bstr)
    }
}
if ($SmokeExit -ne 0) { throw "Zhiyuan smoke failed; retain the report and do not start formal inference." }
Write-Host "[3/3] Smoke passed. Stop and review the report before authorizing any formal block."
