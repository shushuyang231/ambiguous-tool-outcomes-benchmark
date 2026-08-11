[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
Set-Location (Resolve-Path (Join-Path $PSScriptRoot ".."))

Write-Host "[1/4] Safety declaration"
Write-Host "This submission build makes 0 model API calls, reads no API keys, and makes no network request."

Write-Host "[2/4] Resolve an offline Python with ReportLab"
. .\scripts\_resolve_project_python.ps1
$Python = Find-ProjectPython -ProjectRoot (Get-Location).Path
if (-not $Python) {
    throw "No compatible Python 3.11-3.12 interpreter was found."
}
& $Python -c "import reportlab, PIL; print('Using ' + __import__('sys').executable)"
if ($LASTEXITCODE -ne 0) {
    $BundledPython = "C:\Users\Sun\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
    if (-not (Test-Path -LiteralPath $BundledPython)) {
        throw "The selected Python lacks ReportLab/Pillow and the bundled offline runtime is unavailable."
    }
    $Python = $BundledPython
    & $Python -c "import reportlab, PIL; print('Using ' + __import__('sys').executable)"
    if ($LASTEXITCODE -ne 0) { throw "Offline graphics dependencies are unavailable." }
}

Write-Host "[3/4] Rebuild vector figures from frozen aggregate evidence"
& $Python tools\build_sqj_v14_submission_figures.py
if ($LASTEXITCODE -ne 0) { throw "Figure build failed." }

$Package = "paper\sqj_submission\package"
Copy-Item -LiteralPath "paper\references.bib" -Destination "$Package\references.bib" -Force
foreach ($Stem in @("Fig1_qwen_beosr_by_topology", "Fig2_serving_cell_contrasts", "Fig3_status_use_vs_success")) {
    Copy-Item -LiteralPath "paper\sqj_submission\figures\$Stem.pdf" -Destination $Package -Force
    Copy-Item -LiteralPath "paper\sqj_submission\figures\$Stem.eps" -Destination $Package -Force
}

Write-Host "[4/4] Audit journal structure, numbers, citations, hashes, and secrets"
& $Python tools\validate_sqj_submission_package.py
if ($LASTEXITCODE -ne 0) { throw "SQJ submission package audit failed." }

if (-not (Get-Command pdflatex -ErrorAction SilentlyContinue)) {
    Write-Host "Local pdflatex is not installed. Upload paper\sqj_submission\package to Overleaf and compile manuscript.tex with pdfLaTeX."
}
