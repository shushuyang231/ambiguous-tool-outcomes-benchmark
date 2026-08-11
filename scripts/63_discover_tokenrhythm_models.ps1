[CmdletBinding()]
param(
    [switch]$ConfirmAuthenticatedModelDiscovery
)

$ErrorActionPreference = "Stop"
if (-not $ConfirmAuthenticatedModelDiscovery) {
    throw "-ConfirmAuthenticatedModelDiscovery is required. This makes one authenticated GET /v1/models request and zero inference requests."
}
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $ProjectRoot
. (Join-Path $PSScriptRoot "_resolve_project_python.ps1")
$Python = Find-ProjectPython -ProjectRoot $ProjectRoot
if (-not $Python) { throw "No usable Python 3.11 or 3.12 interpreter found." }
$env:PYTHONPATH = ((Resolve-Path "src").Path + [IO.Path]::PathSeparator + $ProjectRoot)
$env:PYTHONDONTWRITEBYTECODE = "1"

Write-Host "[1/4] Safety declaration"
Write-Host "This discovery makes one authenticated model-directory request, zero model-inference requests, and persists no API key or key hash."

Write-Host "[2/4] Audit frozen outcome-blind selection policy"
& $Python tools\audit_tokenrhythm_model_discovery.py
if ($LASTEXITCODE -ne 0) { throw "Token Rhythm discovery commitment audit failed before network use." }

Write-Host "[3/4] Offline discovery tests"
& $Python -m unittest -v tests.test_tokenrhythm_model_discovery
if ($LASTEXITCODE -ne 0) { throw "Token Rhythm discovery tests failed before network use." }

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
    Write-Host "[4/4] Authenticated GET /v1/models; no chat/completions request"
    & $Python tools\discover_tokenrhythm_models.py `
        --confirm "I_APPROVE_TOKENRHYTHM_AUTHENTICATED_MODEL_DIRECTORY_ONLY"
    if ($LASTEXITCODE -ne 0) { throw "Token Rhythm account directory query failed or no frozen candidate is available." }
}
finally {
    if ($TemporaryCredentialSet) {
        [Environment]::SetEnvironmentVariable("TOKENRHYTHM_API_KEY", $null, "Process")
    }
    if ($Bstr -ne [IntPtr]::Zero) {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($Bstr)
    }
}

Write-Host "Discovery complete. No model inference was authorized. Copy the final JSON line into the chat."
