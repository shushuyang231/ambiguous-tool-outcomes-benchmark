param()

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $ProjectRoot

Write-Host "This paper audit makes 0 model API calls, reads no API keys, and makes no network request."

. (Join-Path $PSScriptRoot "_resolve_project_python.ps1")
$Python = Find-ProjectPython -ProjectRoot $ProjectRoot
if (-not $Python) { throw "No usable Python 3.11 or 3.12 interpreter found." }

& $Python "tools\validate_sqj_v14_paper_draft.py"
if ($LASTEXITCODE -ne 0) {
    throw "Paper draft audit failed. Review runs\sqj_v14\paper_draft_validation\draft_validation_report.md."
}
