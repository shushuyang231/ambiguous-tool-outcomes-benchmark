function Find-ProjectPython {
    param([string]$ProjectRoot)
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
