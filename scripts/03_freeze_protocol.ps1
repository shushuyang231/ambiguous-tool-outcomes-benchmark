[CmdletBinding()]
param(
    [switch]$ConfirmFreeze
)

$ErrorActionPreference = "Stop"
if (-not $ConfirmFreeze) {
    throw "Protocol freeze is a research commitment. Use -ConfirmFreeze only after advisor review."
}

$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $ProjectRoot
$Python = (Resolve-Path ".venv\Scripts\python.exe").Path
$env:PYTHONPATH = (Resolve-Path "src").Path

& $Python tools\freeze_protocol.py `
    --protocol protocol\protocol_draft.md `
    --config configs\dry_run.toml `
    --public-data data\public\mock_items.jsonl `
    --gold-data data\gold\mock_gold.jsonl `
    --output protocol\frozen_manifest.json `
    --confirm I_HAVE_REVIEWED_AND_FREEZE_THIS_PROTOCOL

if ($LASTEXITCODE -ne 0) {
    throw "Freeze refused. Draft markers are expected at the current stage."
}
