[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $ProjectRoot
. (Join-Path $PSScriptRoot "_resolve_project_python.ps1")
$Python = Find-ProjectPython -ProjectRoot $ProjectRoot
if (-not $Python) { throw "No usable Python 3.11 interpreter found." }

$env:PYTHONPATH = ((Join-Path $ProjectRoot "src") + [IO.Path]::PathSeparator + $ProjectRoot)
$env:PYTHONDONTWRITEBYTECODE = "1"

$Modules = @(
    "tests.test_ambiguous_analysis",
    "tests.test_ambiguous_outcome_probe",
    "tests.test_ambiguous_task_family_probe",
    "tests.test_confirmatory_suite_probe",
    "tests.test_counterfactual_engine",
    "tests.test_end_to_end",
    "tests.test_parsing_and_leakage",
    "tests.test_precision_design_probe",
    "tests.test_protocol_dry_run_evaluator",
    "tests.test_provider_access_probe",
    "tests.test_safe_evaluators",
    "tests.test_sqj_artifact_release_candidate",
    "tests.test_sqj_v14_cross_source_synthesis",
    "tests.test_sqj_v14_external_validity_audit",
    "tests.test_storage_resume",
    "tests.test_swebench_data_probe"
)

Write-Host "This public-artifact verification makes 0 model API calls, reads no API keys, and makes no network request."
Write-Host "Internal live-run tests bound to nonredistributed provider ledgers are intentionally outside this public test set."
& $Python -m unittest @Modules -v
if ($LASTEXITCODE -ne 0) { throw "Public artifact verification failed." }
