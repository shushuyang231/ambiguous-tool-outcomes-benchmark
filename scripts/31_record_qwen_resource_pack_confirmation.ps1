[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [int]$ObservedDeductionTokens,
    [switch]$ConfirmResourcePackDeduction
)

$ErrorActionPreference = "Stop"
if (-not $ConfirmResourcePackDeduction) {
    throw "Check Alibaba Cloud billing/resource-package usage first, then re-run with -ConfirmResourcePackDeduction."
}
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $ProjectRoot
$Python = (Resolve-Path ".venv\Scripts\python.exe").Path
$env:PYTHONPATH = ((Resolve-Path "src").Path + [IO.Path]::PathSeparator + $ProjectRoot)
$env:PYTHONDONTWRITEBYTECODE = "1"

Write-Host "This records a human billing-console observation. It makes 0 API calls and does not authorize pilot or formal inference."
& $Python tools\record_qwen_resource_pack_confirmation.py `
    --observed-deduction-tokens $ObservedDeductionTokens `
    --confirm "I_VERIFIED_QWEN_PLUS_RESOURCE_PACK_DEDUCTION_IN_ALIBABA_CONSOLE"
if ($LASTEXITCODE -ne 0) { throw "Resource-pack billing evidence did not reconcile." }
