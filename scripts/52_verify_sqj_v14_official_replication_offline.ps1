[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $ProjectRoot
function Find-UsablePython311 {
    $Candidates = @(
        (Join-Path $ProjectRoot ".venv\Scripts\python.exe"),
        "C:\Users\Sun\AppData\Local\Programs\Python\Python311\python.exe",
        "C:\Users\Sun\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
    )
    foreach ($Candidate in $Candidates) {
        if (-not (Test-Path -LiteralPath $Candidate)) { continue }
        $Process = $null
        try {
            $StartInfo = New-Object System.Diagnostics.ProcessStartInfo
            $StartInfo.FileName = $Candidate
            $StartInfo.Arguments = '-c "import sys; raise SystemExit(0 if (3, 11) <= sys.version_info[:2] < (3, 13) else 1)"'
            $StartInfo.UseShellExecute = $false
            $StartInfo.CreateNoWindow = $true
            $StartInfo.RedirectStandardOutput = $true
            $StartInfo.RedirectStandardError = $true
            $Process = New-Object System.Diagnostics.Process
            $Process.StartInfo = $StartInfo
            if ($Process.Start()) {
                [void]$Process.StandardOutput.ReadToEnd()
                [void]$Process.StandardError.ReadToEnd()
                $Process.WaitForExit()
                if ($Process.ExitCode -eq 0) { return $Candidate }
            }
        }
        catch { }
        finally { if ($null -ne $Process) { $Process.Dispose() } }
    }
    return $null
}
$Python = Find-UsablePython311
if (-not $Python) { throw "No usable Python 3.11 interpreter found." }
$env:PYTHONPATH = ((Resolve-Path "src").Path + [IO.Path]::PathSeparator + $ProjectRoot)
$env:PYTHONDONTWRITEBYTECODE = "1"

Write-Host "[1/3] Safety declaration"
Write-Host "This verification makes 0 model API calls, reads no API keys, and makes no network request."

Write-Host "[2/3] Frozen official-replication commitment audit"
& $Python tools\audit_sqj_v14_official_replication_commitment.py
if ($LASTEXITCODE -ne 0) { throw "Official-replication commitment audit failed." }

Write-Host "[3/3] Focused fake-HTTP tests"
& $Python -m unittest discover -s tests -p "test_sqj_v14_official_replication.py" -v
if ($LASTEXITCODE -ne 0) { throw "Official-replication offline tests failed." }

Write-Host "Offline verification finished. No API request was sent."
