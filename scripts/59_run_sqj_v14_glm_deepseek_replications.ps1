[CmdletBinding()]
param(
    [switch]$ConfirmNetworkAndQuotaUse
)

$ErrorActionPreference = "Stop"
if (-not $ConfirmNetworkAndQuotaUse) {
    throw "-ConfirmNetworkAndQuotaUse is required for GLM and DeepSeek API inference."
}
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $ProjectRoot
. (Join-Path $PSScriptRoot "_resolve_project_python.ps1")
$Python = Find-ProjectPython -ProjectRoot $ProjectRoot
if (-not $Python) { throw "No usable Python 3.11 or 3.12 interpreter found." }
$env:PYTHONPATH = ((Resolve-Path "src").Path + [IO.Path]::PathSeparator + $ProjectRoot)
$env:PYTHONDONTWRITEBYTECODE = "1"

Write-Host "[1/6] Audit frozen pre-execution Kimi-to-GLM substitution"
& $Python tools\audit_sqj_v14_glm_deepseek_commitment.py
if ($LASTEXITCODE -ne 0) { throw "Commitment audit failed before network use." }

function Invoke-AmendedProviderBlock {
    param(
        [string]$Provider,
        [string]$CredentialName,
        [string]$SmokeLabel,
        [string]$FormalLabel
    )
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
        Write-Host $SmokeLabel
        & $Python tools\run_sqj_v14_glm_deepseek_smoke.py `
            --provider $Provider `
            --confirm "I_APPROVE_SQJ_V1_4_GLM_DEEPSEEK_SMOKE_ONLY"
        if ($LASTEXITCODE -ne 0) { throw "$Provider smoke failed; stop before formal inference." }

        Write-Host $FormalLabel
        & $Python tools\run_sqj_v14_glm_deepseek_formal.py `
            --provider $Provider `
            --max-pairs 36 `
            --confirm "I_APPROVE_SQJ_V1_4_GLM_DEEPSEEK_FORMAL"
        if ($LASTEXITCODE -ne 0) { throw "$Provider formal subset requested review." }
    }
    finally {
        if ($TemporaryCredentialSet) {
            [Environment]::SetEnvironmentVariable($CredentialName, $null, "Process")
        }
        if ($Bstr -ne [IntPtr]::Zero) {
            [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($Bstr)
        }
    }
}

Invoke-AmendedProviderBlock `
    -Provider "aliyun_glm_beijing" `
    -CredentialName "DASHSCOPE_API_KEY" `
    -SmokeLabel "[2/6] Alibaba Cloud GLM authenticated non-confirmatory smoke" `
    -FormalLabel "[3/6] Alibaba Cloud GLM frozen 36-pair formal subset"

Invoke-AmendedProviderBlock `
    -Provider "deepseek_official" `
    -CredentialName "DEEPSEEK_API_KEY" `
    -SmokeLabel "[4/6] DeepSeek authenticated non-confirmatory smoke" `
    -FormalLabel "[5/6] DeepSeek frozen 36-pair formal subset"

Write-Host "[6/6] Separate offline analysis; GLM is same-platform and DeepSeek is independent-source"
& $Python tools\analyze_sqj_v14_glm_deepseek_replications.py
if ($LASTEXITCODE -ne 0) { throw "Replication acquisition or analysis is incomplete; all rows were retained." }
