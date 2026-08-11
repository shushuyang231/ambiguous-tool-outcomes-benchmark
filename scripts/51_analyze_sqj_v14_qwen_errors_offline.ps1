[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $ProjectRoot
$Python = @(
    (Join-Path $ProjectRoot ".venv\Scripts\python.exe"),
    "C:\Users\Sun\AppData\Local\Programs\Python\Python311\python.exe"
) | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
if (-not $Python) { throw "No usable Python 3.11 interpreter found." }
$env:PYTHONPATH = ((Resolve-Path "src").Path + [IO.Path]::PathSeparator + $ProjectRoot)
$env:PYTHONDONTWRITEBYTECODE = "1"

Write-Host "[1/4] Safety declaration"
Write-Host "This error analysis makes 0 model API calls, reads no API keys, and makes no network request."

Write-Host "[2/4] Frozen plan, parent, report, and data-boundary audit"
& $Python tools\audit_sqj_v14_qwen_error_analysis.py
if ($LASTEXITCODE -ne 0) { throw "Qwen error-analysis freeze audit failed." }

Write-Host "[3/4] Focused offline tests"
& $Python -m unittest discover -s tests -p "test_sqj_v14_qwen_error_analysis.py" -v
if ($LASTEXITCODE -ne 0) { throw "Qwen error-analysis tests failed." }

Write-Host "[4/4] Frozen exploratory error analysis"
& $Python tools\analyze_sqj_v14_qwen_errors.py
if ($LASTEXITCODE -ne 0) { throw "Qwen error analysis failed." }

Write-Host "Qwen error analysis finished. No API request was sent."
