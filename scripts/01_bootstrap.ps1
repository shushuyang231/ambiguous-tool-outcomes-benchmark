[CmdletBinding()]
param(
    [switch]$InstallPython
)

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $ProjectRoot

function Find-Python311 {
    $Launcher = Get-Command py -ErrorAction SilentlyContinue
    if ($null -ne $Launcher) {
        # py.exe writes "no installed Python" to stderr. Under Windows PowerShell
        # 5.1 plus ErrorActionPreference=Stop, a direct probe aborts the script
        # before we can inspect its exit code. Use Process and handle both streams.
        $StartInfo = New-Object System.Diagnostics.ProcessStartInfo
        $StartInfo.FileName = $Launcher.Source
        $StartInfo.Arguments = '-3.11 -c "import sys; print(sys.executable)"'
        $StartInfo.UseShellExecute = $false
        $StartInfo.CreateNoWindow = $true
        $StartInfo.RedirectStandardOutput = $true
        $StartInfo.RedirectStandardError = $true

        $Process = New-Object System.Diagnostics.Process
        $Process.StartInfo = $StartInfo
        [void]$Process.Start()
        $StandardOutput = $Process.StandardOutput.ReadToEnd()
        $StandardError = $Process.StandardError.ReadToEnd()
        $Process.WaitForExit()
        $ExitCode = $Process.ExitCode
        $Process.Dispose()

        if ($ExitCode -eq 0 -and $StandardOutput.Trim()) {
            return ($StandardOutput.Trim() -split "\r?\n" | Select-Object -Last 1).Trim()
        }
        if ($StandardError.Trim()) {
            Write-Verbose "py launcher probe did not find Python 3.11: $($StandardError.Trim())"
        }
    }

    $Candidates = @(
        (Join-Path $env:LocalAppData "Programs\Python\Python311\python.exe"),
        "C:\Program Files\Python311\python.exe"
    )
    foreach ($Candidate in $Candidates) {
        if (Test-Path -LiteralPath $Candidate) {
            return $Candidate
        }
    }
    return $null
}

$Python = Find-Python311
if (-not $Python -and $InstallPython) {
    $Winget = Get-Command winget -ErrorAction SilentlyContinue
    if ($null -eq $Winget) {
        throw "winget is unavailable. Install Python 3.11 x64 from https://www.python.org/downloads/windows/ with the py launcher, then rerun this script."
    }
    $PreviousErrorActionPreference = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    & $Winget.Source install --id Python.Python.3.11 -e --source winget `
        --accept-source-agreements --accept-package-agreements
    $WingetExitCode = $LASTEXITCODE
    $ErrorActionPreference = $PreviousErrorActionPreference
    if ($WingetExitCode -ne 0) {
        throw "winget failed to install Python 3.11. Exit code: $WingetExitCode"
    }
    $Python = Find-Python311
}

if (-not $Python) {
    throw "Python 3.11 was not found. Run .\scripts\01_bootstrap.ps1 -InstallPython"
}

Write-Host "Using Python: $Python"
if (-not (Test-Path -LiteralPath ".venv\Scripts\python.exe")) {
    & $Python -m venv .venv
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to create .venv."
    }
}

$VenvPython = (Resolve-Path ".venv\Scripts\python.exe").Path
& $VenvPython -c "import sys; assert sys.version_info[:2] == (3, 11), sys.version; print(sys.version)"
if ($LASTEXITCODE -ne 0) {
    throw "The virtual environment is not Python 3.11. Remove only this project's .venv and rerun."
}

Write-Host "Environment ready. The offline stage has no third-party Python dependencies and made no network/API requests."
Write-Host "Next: .\scripts\02_verify_offline.ps1"
