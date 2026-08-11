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

Write-Host "[1/6] Audit original commitment and pre-formal smoke-gate amendment"
& $Python tools\audit_sqj_v14_glm_deepseek_commitment.py
if ($LASTEXITCODE -ne 0) { throw "Original commitment audit failed before network use." }
& $Python tools\audit_sqj_v14_smoke_gate_amendment.py
if ($LASTEXITCODE -ne 0) { throw "Smoke-gate amendment audit failed before network use." }

function Invoke-GateAmendedProviderBlock {
    param(
        [string]$Provider,
        [string]$CredentialName,
        [string]$ReviewLabel,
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
        $SmokeReport = Join-Path $ProjectRoot (
            "runs\sqj_v14\glm_deepseek_replication\authenticated_smoke\" +
            $Provider + "\smoke_report.json"
        )
        if (Test-Path -LiteralPath $SmokeReport) {
            Write-Host "Reusing the retained non-confirmatory $Provider smoke; no smoke response is resampled."
        }
        else {
            Write-Host "Running the first retained non-confirmatory $Provider smoke."
            & $Python tools\run_sqj_v14_glm_deepseek_smoke.py `
                --provider $Provider `
                --confirm "I_APPROVE_SQJ_V1_4_GLM_DEEPSEEK_SMOKE_ONLY"
            $SourceSmokeExit = $LASTEXITCODE
            Write-Host "Source smoke exit code: $SourceSmokeExit. The technical review below is authoritative for formal access."
        }

        Write-Host $ReviewLabel
        & $Python tools\review_sqj_v14_glm_deepseek_smoke_gate.py --provider $Provider
        if ($LASTEXITCODE -ne 0) { throw "$Provider failed the technical smoke compatibility gate." }

        Write-Host $FormalLabel
        & $Python tools\run_sqj_v14_glm_deepseek_formal_gate_amended.py `
            --provider $Provider `
            --max-pairs 36 `
            --confirm "I_APPROVE_SQJ_V1_4_SMOKE_GATE_AMENDED_FORMAL"
        if ($LASTEXITCODE -ne 0) { throw "$Provider formal subset requested review; all rows were retained." }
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

Invoke-GateAmendedProviderBlock `
    -Provider "aliyun_glm_beijing" `
    -CredentialName "DASHSCOPE_API_KEY" `
    -ReviewLabel "[2/6] Review retained Alibaba GLM smoke as technical compatibility evidence" `
    -FormalLabel "[3/6] Alibaba GLM unchanged frozen 36-pair formal subset"

Invoke-GateAmendedProviderBlock `
    -Provider "deepseek_official" `
    -CredentialName "DEEPSEEK_API_KEY" `
    -ReviewLabel "[4/6] Review retained DeepSeek smoke under the same technical gate" `
    -FormalLabel "[5/6] DeepSeek unchanged frozen 36-pair formal subset"

Write-Host "[6/6] Separate offline analysis; GLM is same-platform and DeepSeek is independent-source"
& $Python tools\analyze_sqj_v14_glm_deepseek_replications.py
if ($LASTEXITCODE -ne 0) { throw "Replication acquisition or analysis is incomplete; all rows were retained." }
