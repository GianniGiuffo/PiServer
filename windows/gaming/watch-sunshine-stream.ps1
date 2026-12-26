# Run in the interactive user's session, without elevation. Sunshine opens
# video and audio UDP sockets for the lifetime of a streaming broadcast.
[CmdletBinding()]
param([int]$BasePort = 47989)

$ErrorActionPreference = 'Stop'
$watcherPath = Join-Path $PSScriptRoot 'PrimaryWindowWatcher.ps1'
$session = [Diagnostics.Process]::GetCurrentProcess().SessionId
$videoPort = $BasePort + 9
$audioPort = $BasePort + 11

function Test-SunshineStream {
    $ports = [Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveUdpListeners().Port
    if ($ports -notcontains $videoPort -or $ports -notcontains $audioPort) { return $false }
    $hosts = @(Get-Process -Name sunshine -ErrorAction SilentlyContinue |
        Where-Object { $_.SessionId -eq $session })
    foreach ($server in $hosts) {
        $sockets = @(Get-NetUDPEndpoint -OwningProcess $server.Id -LocalPort $videoPort,$audioPort -ErrorAction SilentlyContinue)
        if ($sockets.LocalPort -contains $videoPort -and $sockets.LocalPort -contains $audioPort) {
            return $true
        }
    }
    return $false
}

function Sync-WindowWatcher([bool]$Streaming) {
    if ($script:child -and $script:child.HasExited) {
        $script:child.Dispose()
        $script:child = $null
    }
    if ($Streaming -and !$script:child) {
        $arguments = '-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File "{0}" -Mode Watch' -f $watcherPath
        $script:child = Start-Process -FilePath "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" -ArgumentList $arguments -WindowStyle Hidden -PassThru
    } elseif (!$Streaming -and $script:child) {
        # Only terminate the process we started, never a PID read from disk.
        if (!$script:child.HasExited) { $script:child.Kill() }
        [void]$script:child.WaitForExit(3000)
        $script:child.Dispose()
        $script:child = $null
    }
}

if ($MyInvocation.InvocationName -eq '.') { return }
$created = $false
$guard = [Threading.Mutex]::new($true, 'Local\PiServerSunshineWindowWatcher', [ref]$created)
if (!$created) { $guard.Dispose(); return }
$script:child = $null
try {
    while ($true) {
        try {
            Sync-WindowWatcher (Test-SunshineStream)
        } catch {
            Set-Content -LiteralPath (Join-Path $PSScriptRoot 'watcher-error.log') -Value "$(Get-Date -Format o) $_"
            Sync-WindowWatcher $false
        }
        Start-Sleep -Seconds 2
    }
} finally {
    Sync-WindowWatcher $false
    $guard.ReleaseMutex()
    $guard.Dispose()
}
