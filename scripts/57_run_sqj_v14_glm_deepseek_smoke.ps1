[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)]
    [ValidateSet("aliyun_glm_beijing", "deepseek_official")]
    [string]$Provider,
    [switch]$ConfirmNetworkAndQuotaUse
)

$ErrorActionPreference = "Stop"
if (-not $ConfirmNetworkAndQuotaUse) {
    throw "-ConfirmNetworkAndQuotaUse is required for authenticated smoke requests."
}
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $ProjectRoot
. (Join-Path $PSScriptRoot "_resolve_project_python.ps1")
$Python = Find-ProjectPython -ProjectRoot $ProjectRoot
if (-not $Python) { throw "No usable Python 3.11 or 3.12 interpreter found." }
$env:PYTHONPATH = ((Resolve-Path "src").Path + [IO.Path]::PathSeparator + $ProjectRoot)
$env:PYTHONDONTWRITEBYTECODE = "1"

& $Python tools\audit_sqj_v14_glm_deepseek_commitment.py
if ($LASTEXITCODE -ne 0) { throw "Commitment audit failed before network use." }

$CredentialName = if ($Provider -eq "aliyun_glm_beijing") { "DASHSCOPE_API_KEY" } else { "DEEPSEEK_API_KEY" }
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
    & $Python tools\run_sqj_v14_glm_deepseek_smoke.py `
        --provider $Provider `
        --confirm "I_APPROVE_SQJ_V1_4_GLM_DEEPSEEK_SMOKE_ONLY"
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
if ($SmokeExit -ne 0) { throw "Amended provider smoke failed; retained logs require review." }
