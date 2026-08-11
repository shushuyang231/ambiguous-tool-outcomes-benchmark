param(
    [switch]$AllowAuthorPlaceholders
)

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $ProjectRoot

Write-Host "This packaging step makes 0 model API calls, reads no API keys, and makes no network request."

$ValidationPath = Join-Path $ProjectRoot "runs\sqj_v14\submission_validation\validation_report.json"
if (-not (Test-Path $ValidationPath)) {
    throw "Run .\scripts\79_audit_sqj_novelty_realism_offline.ps1 first."
}
$Validation = Get-Content -Raw $ValidationPath | ConvertFrom-Json
if (@($Validation.hard_failures).Count -ne 0) {
    throw "Submission validation has hard failures; do not package."
}
$Placeholders = @($Validation.unresolved_placeholders)
if ($Placeholders.Count -gt 0 -and -not $AllowAuthorPlaceholders) {
    throw "Human author/repository placeholders remain. Re-run with -AllowAuthorPlaceholders only for a private draft compile."
}

$PackageDir = Join-Path $ProjectRoot "paper\sqj_submission\package"
$Archive = Join-Path $ProjectRoot "paper\sqj_submission\sqj_overleaf_draft_2026-08-11.zip"
Compress-Archive -Path (Join-Path $PackageDir "*") -DestinationPath $Archive -CompressionLevel Optimal -Force
$Hash = (Get-FileHash -Algorithm SHA256 $Archive).Hash.ToLowerInvariant()

[pscustomobject]@{
    candidate_decision = if ($Placeholders.Count -eq 0) { "FINAL OVERLEAF PACKAGE BUILT" } else { "PRIVATE DRAFT OVERLEAF PACKAGE BUILT WITH HUMAN PLACEHOLDERS" }
    model_api_calls = 0
    network_requests = 0
    archive = $Archive
    bytes = (Get-Item $Archive).Length
    sha256 = $Hash
    unresolved_placeholders = $Placeholders
} | ConvertTo-Json -Depth 4
