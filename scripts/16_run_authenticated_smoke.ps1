[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("aliyun_qwen_beijing", "aliyun_glm_beijing", "aliyun_kimi_beijing", "deepseek_official")]
    [string]$Provider,

    [switch]$ConfirmNetworkAndCost
)

$ErrorActionPreference = "Stop"
if (-not $ConfirmNetworkAndCost) {
    throw "This command uses an official paid API. Re-run with -ConfirmNetworkAndCost only after reviewing the frozen smoke plan."
}

$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $ProjectRoot
$Python = (Resolve-Path ".venv\Scripts\python.exe").Path
$env:PYTHONPATH = ((Resolve-Path "src").Path + [IO.Path]::PathSeparator + $ProjectRoot)
$env:PYTHONDONTWRITEBYTECODE = "1"

$EnvironmentByProvider = @{
    "aliyun_qwen_beijing" = "DASHSCOPE_API_KEY"
    "aliyun_glm_beijing" = "DASHSCOPE_API_KEY"
    "aliyun_kimi_beijing" = "DASHSCOPE_API_KEY"
    "deepseek_official" = "DEEPSEEK_API_KEY"
}
$CredentialEnvironment = $EnvironmentByProvider[$Provider]
$ExistingCredential = [Environment]::GetEnvironmentVariable($CredentialEnvironment, "Process")
$TemporaryCredentialSet = $false
$Bstr = [IntPtr]::Zero

if ([string]::IsNullOrWhiteSpace($ExistingCredential)) {
    $SecureCredential = Read-Host "Enter $CredentialEnvironment (hidden; never written to disk)" -AsSecureString
    $Bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($SecureCredential)
    $PlainCredential = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($Bstr)
    [Environment]::SetEnvironmentVariable($CredentialEnvironment, $PlainCredential, "Process")
    $PlainCredential = $null
    $TemporaryCredentialSet = $true
}

try {
    Write-Host "[1/2] Re-check frozen protocol before network use"
    & $Python tools\protocol_freeze_audit.py --output-dir "runs\protocol_freeze_audit"
    if ($LASTEXITCODE -ne 0) { throw "Frozen protocol audit failed; no live request is allowed." }

    Write-Host "[2/2] Authenticated non-confirmatory smoke for $Provider"
    Write-Host "Hard safety cap: 18 HTTP attempts. This smoke is never included as confirmatory evidence."
    & $Python tools\authenticated_smoke.py `
        --provider $Provider `
        --confirm I_APPROVE_AUTHENTICATED_SMOKE_ONLY
    if ($LASTEXITCODE -ne 0) { throw "Authenticated smoke returned NO-GO. Keep its report and do not rerun under a new ID without review." }
}
finally {
    if ($TemporaryCredentialSet) {
        [Environment]::SetEnvironmentVariable($CredentialEnvironment, $null, "Process")
    }
    if ($Bstr -ne [IntPtr]::Zero) {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($Bstr)
    }
}
