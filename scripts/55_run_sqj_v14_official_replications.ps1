[CmdletBinding()]
param(
    [switch]$ConfirmNetworkAndOfficialCost
)

$ErrorActionPreference = "Stop"
if (-not $ConfirmNetworkAndOfficialCost) {
    throw "-ConfirmNetworkAndOfficialCost is required for official API inference."
}
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $ProjectRoot
function Find-UsablePython311 {
    $Candidates = @(
        (Join-Path $ProjectRoot ".venv\Scripts\python.exe"),
        "C:\Users\Sun\AppData\Local\Programs\Python\Python311\python.exe",
        "C:\Users\Sun\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
    )
    foreach ($Candidate in $Candidates) {
        if (-not (Test-Path -LiteralPath $Candidate)) { continue }
        $Process = $null
        try {
            $StartInfo = New-Object System.Diagnostics.ProcessStartInfo
            $StartInfo.FileName = $Candidate
            $StartInfo.Arguments = '-c "import sys; raise SystemExit(0 if (3, 11) <= sys.version_info[:2] < (3, 13) else 1)"'
            $StartInfo.UseShellExecute = $false
            $StartInfo.CreateNoWindow = $true
            $StartInfo.RedirectStandardOutput = $true
            $StartInfo.RedirectStandardError = $true
            $Process = New-Object System.Diagnostics.Process
            $Process.StartInfo = $StartInfo
            if ($Process.Start()) {
                [void]$Process.StandardOutput.ReadToEnd()
                [void]$Process.StandardError.ReadToEnd()
                $Process.WaitForExit()
                if ($Process.ExitCode -eq 0) { return $Candidate }
            }
        }
        catch { }
        finally { if ($null -ne $Process) { $Process.Dispose() } }
    }
    return $null
}
$Python = Find-UsablePython311
if (-not $Python) { throw "No usable Python 3.11 interpreter found." }
$env:PYTHONPATH = ((Resolve-Path "src").Path + [IO.Path]::PathSeparator + $ProjectRoot)
$env:PYTHONDONTWRITEBYTECODE = "1"

Write-Host "[1/6] Audit frozen official-replication commitment"
& $Python tools\audit_sqj_v14_official_replication_commitment.py
if ($LASTEXITCODE -ne 0) { throw "Commitment audit failed before network use." }

function Invoke-OfficialProviderBlock {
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
        & $Python tools\run_sqj_v14_official_replication_smoke.py `
            --provider $Provider `
            --confirm "I_APPROVE_SQJ_V1_4_OFFICIAL_REPLICATION_SMOKE_ONLY"
        if ($LASTEXITCODE -ne 0) { throw "$Provider smoke failed; stop before formal inference." }

        Write-Host $FormalLabel
        & $Python tools\run_sqj_v14_official_replication_formal.py `
            --provider $Provider `
            --max-pairs 36 `
            --confirm "I_APPROVE_SQJ_V1_4_OFFICIAL_REPLICATION_FORMAL"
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

Invoke-OfficialProviderBlock `
    -Provider "moonshot_kimi_official" `
    -CredentialName "MOONSHOT_API_KEY" `
    -SmokeLabel "[2/6] Kimi authenticated non-confirmatory smoke" `
    -FormalLabel "[3/6] Kimi frozen 36-pair formal subset"

Invoke-OfficialProviderBlock `
    -Provider "deepseek_official" `
    -CredentialName "DEEPSEEK_API_KEY" `
    -SmokeLabel "[4/6] DeepSeek authenticated non-confirmatory smoke" `
    -FormalLabel "[5/6] DeepSeek frozen 36-pair formal subset"

Write-Host "[6/6] Separate offline replication analysis (no pooling or ranking)"
& $Python tools\analyze_sqj_v14_official_replications.py
if ($LASTEXITCODE -ne 0) { throw "Official replication acquisition or analysis is incomplete; all rows were retained." }
