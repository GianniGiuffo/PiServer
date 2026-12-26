# Run once as the Windows user who will sign in through Moonlight.
[CmdletBinding()]
param(
    [string]$Sunshine = 'E:\Sunshine',
    [string]$ExpectedWatcherHash = 'DC32E2C16CD7F8A5FF0D7E14447ACF65DFC4E213E45582038B589286742DE898'
)
$ErrorActionPreference = 'Stop'
$config = Join-Path $Sunshine 'config\sunshine.conf'
$source = Join-Path $Sunshine 'SunshineTools\PrimaryWindowWatcher.ps1'
$destination = Join-Path $env:LOCALAPPDATA 'PiServer\WindowWatcher'
$watcher = Join-Path $destination 'PrimaryWindowWatcher.ps1'
$monitor = Join-Path $destination 'watch-sunshine-stream.ps1'
$run = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
$name = 'PiServerSunshineWindowWatcher'
$command = '"{0}\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File "{1}"' -f $env:SystemRoot,$monitor
if ($command.Length -gt 260) { throw 'Percorso di avvio troppo lungo.' }
if ((Get-FileHash -LiteralPath $source).Hash -ne $ExpectedWatcherHash) {
    throw 'Verificare il contenuto e il valore SHA256 del watcher prima di installarlo.'
}

$original = [IO.File]::ReadAllText($config)
$pattern = '(?m)^global_prep_cmd[ \t]*=[ \t]*([^\r\n]*)\r?$'
$lines = [regex]::Matches($original, $pattern)
if ($lines.Count -ne 1) { throw 'Configurazione dei comandi Sunshine inattesa.' }
$hooks = @($lines[0].Groups[1].Value | ConvertFrom-Json)
$expected = 'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "{0}" -Mode ' -f $source
$oldRun = (Get-Item -LiteralPath $run).GetValue($name)
if ($oldRun -and $oldRun -ne $command) { throw 'Avvio automatico gia occupato.' }
$installed = $oldRun -eq $command -and $lines[0].Groups[1].Value.Trim() -eq '[]'
if (!$installed -and ($hooks.Count -ne 1 -or $hooks[0].do -ne ($expected + 'Start') -or
    $hooks[0].undo -ne ($expected + 'Stop'))) {
    throw 'Comandi Sunshine diversi da quelli previsti. Nessuna modifica.'
}
if ($original -match '(?m)^port\s*=\s*(\d+)' -and $Matches[1] -ne '47989') {
    throw 'Verificare la porta di base di Sunshine.'
}
$updated = [regex]::Replace($original, $pattern, 'global_prep_cmd = []')
New-Item -ItemType Directory -Path $destination -Force | Out-Null
if (!$installed) {
    $backup = Join-Path $destination ('sunshine.conf.' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.bak')
    Copy-Item -LiteralPath $config -Destination $backup -ErrorAction Stop
    Write-Output "Backup: $backup"
}
Copy-Item -LiteralPath $source -Destination $watcher -Force
if ((Get-FileHash -LiteralPath $watcher).Hash -ne $ExpectedWatcherHash) {
    throw 'Copia del watcher non verificata.'
}
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'watch-sunshine-stream.ps1') -Destination $monitor -Force
if (!$installed) {
    if ([IO.File]::ReadAllText($config) -cne $original) { throw 'Configurazione modificata nel frattempo.' }
    Set-ItemProperty -LiteralPath $run -Name $name -Value $command -Type String
    try {
        [IO.File]::WriteAllText($config, $updated, [Text.UTF8Encoding]::new($false))
        if ([IO.File]::ReadAllText($config) -cne $updated) { throw 'Verifica configurazione fallita.' }
    } catch {
        if (!$oldRun) { Remove-ItemProperty -LiteralPath $run -Name $name }
        if ([IO.File]::ReadAllText($config) -cne $original) {
            Copy-Item -LiteralPath $backup -Destination $config -Force
        }
        throw
    }
}
if ((Get-ItemPropertyValue -LiteralPath $run -Name $name) -ne $command) { throw 'Avvio non registrato.' }
Write-Output "Watcher installato per $env:USERNAME. Attivo dal prossimo riavvio."
