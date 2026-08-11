[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("aliyun_qwen_beijing", "aliyun_glm_beijing", "aliyun_kimi_beijing", "deepseek_official")]
    [string]$Provider,

    [ValidateRange(1, 153)]
    [int]$MaxPairs = 5,

    [switch]$ConfirmNetworkAndPilotCost
)

$ErrorActionPreference = "Stop"
if (-not $ConfirmNetworkAndPilotCost) {
    throw "This command uses an official paid API for the frozen pilot. Re-run with -ConfirmNetworkAndPilotCost after the provider smoke passes."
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
    Write-Host "Running the next $MaxPairs schedule rows for $Provider. Completed rows are reused; outcome-based selection is impossible."
    & $Python tools\run_live_schedule.py `
        --kind pilot `
        --provider $Provider `
        --max-pairs $MaxPairs `
        --confirm I_APPROVE_FROZEN_PILOT
    if ($LASTEXITCODE -ne 0) { throw "Pilot block stopped. Keep all rows and review the progress report before any continuation." }
}
finally {
    if ($TemporaryCredentialSet) {
        [Environment]::SetEnvironmentVariable($CredentialEnvironment, $null, "Process")
    }
    if ($Bstr -ne [IntPtr]::Zero) {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($Bstr)
    }
}
