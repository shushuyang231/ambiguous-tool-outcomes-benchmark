[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $ProjectRoot

Write-Host "This diagnostic makes 0 model API calls, reads no API keys, and makes no network request."

$ProxyVariables = @("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY")
$ProxyEnvironmentPresence = @{}
foreach ($Name in $ProxyVariables) {
    $Value = [Environment]::GetEnvironmentVariable($Name, "Process")
    $ProxyEnvironmentPresence[$Name] = -not [string]::IsNullOrWhiteSpace($Value)
}

$InternetSettings = Get-ItemProperty `
    -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings" `
    -ErrorAction SilentlyContinue

$Adapters = @()
$DefaultRouteInterfaces = @()
$AdapterInspectionError = $null
try {
    $Adapters = @(
        Get-NetAdapter -IncludeHidden -ErrorAction Stop |
            Where-Object { $_.Status -eq "Up" } |
            ForEach-Object {
                [ordered]@{
                    name = $_.Name
                    description = $_.InterfaceDescription
                    status = [string]$_.Status
                }
            }
    )
    $DefaultRouteInterfaces = @(
        Get-NetRoute `
            -AddressFamily IPv4 `
            -DestinationPrefix "0.0.0.0/0" `
            -ErrorAction Stop |
            Sort-Object RouteMetric |
            Select-Object -ExpandProperty InterfaceAlias -Unique
    )
}
catch {
    $AdapterInspectionError = $_.Exception.Message
}

$AdapterTunnelPattern = "(^|[-_. ()])(tun|tap|wintun|wireguard|vpn|clash|mihomo|v2ray|xray|sing-box|tailscale|zerotier)([-_. ()]|$)"
$ProcessTunnelPattern = "clash|mihomo|v2ray|xray|sing-box|tailscale|zerotier|wireguard|nekoray|hiddify|tunnel"
$TunnelCandidates = @(
    $Adapters |
        Where-Object {
            $_.name -match $AdapterTunnelPattern -or
            $_.description -match $AdapterTunnelPattern
        }
)

$ProcessCandidates = @(
    Get-Process -ErrorAction SilentlyContinue |
        Where-Object { $_.ProcessName -match $ProcessTunnelPattern } |
        Select-Object -ExpandProperty ProcessName -Unique
)

$HasExplicitProxy = (
    $ProxyEnvironmentPresence.HTTP_PROXY -or
    $ProxyEnvironmentPresence.HTTPS_PROXY -or
    $ProxyEnvironmentPresence.ALL_PROXY -or
    [int]$InternetSettings.ProxyEnable -eq 1
)
$HasTunnelRouteEvidence = $TunnelCandidates.Count -gt 0
$HasTunnelProcessOnly = $ProcessCandidates.Count -gt 0 -and -not $HasTunnelRouteEvidence

$Interpretation = if ($HasTunnelRouteEvidence) {
    "An active TUN/VPN-like adapter is visible and may affect Python's direct HTTPS path. Review the route before paid calls resume."
}
elseif ($HasTunnelProcessOnly -and -not $AdapterInspectionError) {
    "A tunnel-named process is running, but no active TUN/VPN adapter is visible and the process alone does not show that Python's direct HTTPS traffic traverses it."
}
elseif ($HasExplicitProxy) {
    "An explicit proxy is configured, but the current Python runtime does not intentionally consume it. A separate TUN route is not shown."
}
elseif ($AdapterInspectionError) {
    "No explicit proxy was detected, but adapter inspection failed. Paste this report for review before resuming."
}
else {
    "No explicit proxy or recognizable active TUN/VPN path was detected. The two disconnects cannot be attributed to a proxy from local configuration evidence."
}

[ordered]@{
    diagnostic_complete = $true
    model_api_calls = 0
    api_keys_read = $false
    network_requests = 0
    process_proxy_environment_present = $ProxyEnvironmentPresence
    windows_internet_proxy_enabled = [int]$InternetSettings.ProxyEnable -eq 1
    active_adapters = $Adapters
    default_route_interfaces = $DefaultRouteInterfaces
    tunnel_adapter_candidates = $TunnelCandidates
    tunnel_process_candidates = $ProcessCandidates
    tunnel_route_evidence = $HasTunnelRouteEvidence
    tunnel_process_only = $HasTunnelProcessOnly
    adapter_inspection_error = $AdapterInspectionError
    interpretation = $Interpretation
} | ConvertTo-Json -Depth 6
