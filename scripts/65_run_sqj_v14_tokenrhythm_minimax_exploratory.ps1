[CmdletBinding()]
param(
    [switch]$ConfirmNetworkAndExploratoryCost
)

$ErrorActionPreference = "Stop"
if (-not $ConfirmNetworkAndExploratoryCost) {
    throw "-ConfirmNetworkAndExploratoryCost is required for Token Rhythm model inference."
}
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $ProjectRoot
. (Join-Path $PSScriptRoot "_resolve_project_python.ps1")
$Python = Find-ProjectPython -ProjectRoot $ProjectRoot
if (-not $Python) { throw "No usable Python 3.11 or 3.12 interpreter found." }
$env:PYTHONPATH = ((Resolve-Path "src").Path + [IO.Path]::PathSeparator + $ProjectRoot)
$env:PYTHONDONTWRITEBYTECODE = "1"

Write-Host "[1/5] Audit frozen exploratory commitment before network use"
& $Python tools\audit_sqj_v14_tokenrhythm_commitment.py
if ($LASTEXITCODE -ne 0) { throw "Token Rhythm commitment audit failed before network use." }

Write-Host "[2/5] Focused fake-HTTP regression tests"
& $Python -m unittest -v tests.test_sqj_v14_tokenrhythm_replication
if ($LASTEXITCODE -ne 0) { throw "Token Rhythm offline tests failed before network use." }

$ExistingCredential = [Environment]::GetEnvironmentVariable("TOKENRHYTHM_API_KEY", "Process")
$TemporaryCredentialSet = $false
$Bstr = [IntPtr]::Zero
if ([string]::IsNullOrWhiteSpace($ExistingCredential)) {
    $SecureCredential = Read-Host "Enter TOKENRHYTHM_API_KEY (hidden; never written to disk)" -AsSecureString
    $Bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($SecureCredential)
    $PlainCredential = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($Bstr)
    [Environment]::SetEnvironmentVariable("TOKENRHYTHM_API_KEY", $PlainCredential, "Process")
    $PlainCredential = $null
    $TemporaryCredentialSet = $true
}
try {
    $SmokeReport = Join-Path $ProjectRoot `
        "runs\sqj_v14\tokenrhythm_minimax\authenticated_smoke\tokenrhythm_minimax_m27\smoke_report.json"
    if (Test-Path -LiteralPath $SmokeReport) {
        $Smoke = Get-Content -Raw -LiteralPath $SmokeReport | ConvertFrom-Json
        if ($Smoke.candidate_decision -like "GO TO FROZEN TOKENRHYTHM*") {
            Write-Host "[3/5] Reuse retained non-confirmatory technical smoke; no smoke response is resampled"
        }
        else {
            throw "A retained Token Rhythm smoke is not technically compatible. Keep it and copy its report into the chat."
        }
    }
    else {
        Write-Host "[3/5] One retained non-confirmatory MiniMax technical smoke"
        & $Python tools\run_sqj_v14_tokenrhythm_smoke.py `
            --confirm "I_APPROVE_SQJ_V1_4_TOKENRHYTHM_MINIMAX_SMOKE"
        if ($LASTEXITCODE -ne 0) { throw "Token Rhythm technical smoke failed; all records were retained." }
    }

    Write-Host "[4/5] Frozen 36-pair exploratory block; completed responses are never resampled"
    & $Python tools\run_sqj_v14_tokenrhythm_formal.py `
        --max-pairs 36 `
        --confirm "I_APPROVE_SQJ_V1_4_TOKENRHYTHM_MINIMAX_EXPLORATORY_FORMAL"
    if ($LASTEXITCODE -ne 0) { throw "Token Rhythm exploratory block requested review; all rows were retained." }

    Write-Host "[5/5] Offline state/protocol analysis; no network request"
    & $Python tools\analyze_sqj_v14_tokenrhythm_replication.py
    if ($LASTEXITCODE -ne 0) { throw "Token Rhythm acquisition or offline analysis is incomplete; all rows were retained." }
}
finally {
    if ($TemporaryCredentialSet) {
        [Environment]::SetEnvironmentVariable("TOKENRHYTHM_API_KEY", $null, "Process")
    }
    if ($Bstr -ne [IntPtr]::Zero) {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($Bstr)
    }
}

Write-Host "Token Rhythm exploratory replication finished. Copy the final formal and analysis JSON lines into the chat."
