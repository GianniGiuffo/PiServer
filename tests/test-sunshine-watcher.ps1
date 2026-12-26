# Test using two temporary loopback ports. No Sunshine stream is created.
[CmdletBinding()]
param([string]$Directory = (Join-Path $env:LOCALAPPDATA 'PiServer\WindowWatcher'))

$ErrorActionPreference = 'Stop'
$loopback = [Net.IPAddress]::Loopback
$video = [Net.Sockets.UdpClient]::new([Net.IPEndPoint]::new($loopback, 0))
$audio = $null
$child = $null
try {
    $port = $video.Client.LocalEndPoint.Port
    $audio = [Net.Sockets.UdpClient]::new([Net.IPEndPoint]::new($loopback, $port + 2))
    . (Join-Path $Directory 'watch-sunshine-stream.ps1') -BasePort ($port - 9)
    if (Test-SunshineStream) { throw 'Unrelated UDP sockets mistaken for Sunshine' }

    # Substitute only process discovery. Use the actual Windows UDP owner table.
    function Get-Process {
        param($Name, $ErrorAction)
        if ($Name -ne 'sunshine') { throw 'Unexpected process request' }
        [Diagnostics.Process]::GetCurrentProcess()
    }
    if (!(Test-SunshineStream)) { throw 'Missed stream present before login' }
    Sync-WindowWatcher (Test-SunshineStream)
    Start-Sleep -Seconds 2
    if (!$child -or $child.HasExited) { throw 'Watcher failed to start' }
    $first = $child.Id
    Sync-WindowWatcher (Test-SunshineStream)
    if ($first -ne $child.Id) { throw 'Duplicate watcher' }
    $child.Kill()
    [void]$child.WaitForExit(3000)
    Sync-WindowWatcher (Test-SunshineStream)
    Start-Sleep -Seconds 2
    if (!$child -or $child.HasExited -or $child.Id -eq $first) { throw 'Failed recovery' }
    $audio.Dispose()
    if (Test-SunshineStream) { throw 'Missed disconnect' }
    Sync-WindowWatcher (Test-SunshineStream)
    if ($child) { throw 'Failed to stop watcher' }
    $audio = [Net.Sockets.UdpClient]::new([Net.IPEndPoint]::new($loopback, $port + 2))
    Sync-WindowWatcher (Test-SunshineStream)
    Start-Sleep -Seconds 2
    if (!$child -or $child.HasExited) { throw 'Failed reconnect' }
    'PASS: owner, pre-existing stream, single instance, recovery, disconnect, reconnect'
} finally {
    if ($child) { Sync-WindowWatcher $false }
    $video.Dispose()
    if ($audio) { $audio.Dispose() }
}
