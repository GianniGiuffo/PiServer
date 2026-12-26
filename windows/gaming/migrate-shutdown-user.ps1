#Requires -RunAsAdministrator
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidateSet('Stage','Finalize','Rollback')][string]$Phase,
    [Parameter(Mandatory)][string]$UserName,
    [Parameter(Mandatory)][ipaddress]$ControllerIP,
    [Parameter(Mandatory)][string]$PublicKey
)
$ErrorActionPreference = 'Stop'
$root = Join-Path $env:ProgramData 'ssh'
$config = Join-Path $root 'sshd_config'
$backup = "$config.before-manual-login"
$keyFile = Join-Path $root 'piserver_shutdown_keys'
$sshd = Join-Path $env:SystemRoot 'System32\OpenSSH\sshd.exe'
$ip = $ControllerIP.IPAddressToString
if ($ip -notmatch '^100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d+\.\d+$' -or
    $UserName -cnotmatch '^[a-z0-9._-]{1,64}$' -or $UserName -eq 'gaming' -or
    $PublicKey -cnotmatch '\Assh-ed25519 [A-Za-z0-9+/]{68}\z') { throw 'Invalid controller parameters' }
$target = Get-LocalUser -Name $UserName
if (!$target.Enabled -or (Get-LocalGroupMember -SID S-1-5-32-544).SID.Value -notcontains $target.SID.Value) {
    throw 'Expected an enabled local administrator'
}
$rule = Get-NetFirewallRule -Name 'PiServer-Gaming-Shutdown-SSH'
$remote = @(($rule | Get-NetFirewallAddressFilter).RemoteAddress)
if ($remote.Count -ne 1 -or $remote[0] -ne $ip -or $rule.Enabled -ne 'True') {
    throw 'Check firewall restriction first'
}
if (Get-NetTCPConnection -LocalPort 22 -State Established -ErrorAction SilentlyContinue) {
    throw 'SSH connection in use'
}
if ((Get-FileHash 'C:\ProgramData\PiServer\gaming-power.ps1').Hash -ne
    '44F2310AAAF8C26C6585EFFC77D91F1A4402D64A4A89A7EAB827DC94D12705F7') { throw 'Unexpected forced command' }

# This host runs a dedicated SSH server. Use a separate public key file and
# force the shutdown handler globally, including for subsystem requests.
$marker = '# PISERVER SHUTDOWN ONLY'
$old = [IO.File]::ReadAllText($config)
$legacy = $old.Contains('# BEGIN PISERVER GAMING CONTROLLER') -and $old.Contains('AllowUsers gaming')
if (!$legacy -and !$old.StartsWith($marker)) { throw 'Not a dedicated PiServer configuration' }
$allow = "$UserName@$ip"
$extra = ''
if ($Phase -eq 'Stage') {
    $allow += " gaming@$ip"
    $extra = "Match User gaming" + [Environment]::NewLine + '    AuthorizedKeysFile .ssh/authorized_keys'
}
if ($Phase -eq 'Finalize' -and !$old.StartsWith($marker)) { throw 'Stage and test first' }
$next = @"
$marker
AllowUsers $allow
AuthenticationMethods publickey
PubkeyAuthentication yes
PasswordAuthentication no
AuthorizedKeysFile __PROGRAMDATA__/ssh/piserver_shutdown_keys
PermitTTY no
PermitTunnel no
DisableForwarding yes
PermitUserRC no
ForceCommand C:/Windows/System32/WindowsPowerShell/v1.0/powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File C:/ProgramData/PiServer/gaming-power.ps1
$extra
"@
if ($Phase -eq 'Rollback') {
    if (!$old.StartsWith($marker)) { throw 'No migration to roll back' }
    $next = [IO.File]::ReadAllText($backup)
} else {
    if ($legacy) {
        if (Test-Path $backup) {
            if ([IO.File]::ReadAllText($backup) -cne $old) { throw 'Existing backup differs' }
        } else { Copy-Item -LiteralPath $config -Destination $backup }
    }
    $entry = 'from="' + $ip + '" ' + $PublicKey
    if (Test-Path $keyFile) {
        if ([IO.File]::ReadAllText($keyFile).Trim() -cne $entry) { throw 'Existing controller key differs' }
    } else {
        Set-Content -LiteralPath $keyFile -Value $entry -Encoding ascii
    }
    & icacls.exe $keyFile /inheritance:r /grant:r '*S-1-5-18:F' '*S-1-5-32-544:F' | Out-Null
    if ($LASTEXITCODE) { throw 'Key permissions failed' }
    & icacls.exe $keyFile /setowner '*S-1-5-32-544' | Out-Null
    if ($LASTEXITCODE) { throw 'Key ownership failed' }
}
$candidate = Join-Path $root 'sshd_config.piserver-check'
Set-Content -LiteralPath $candidate -Value $next -Encoding ascii
$check = & $sshd -t -f $candidate 2>&1
if ($LASTEXITCODE) { throw "sshd validation failed: $check" }
if ($Phase -ne 'Rollback') {
    $effective = & $sshd -T -f $candidate -C "user=$UserName,host=mini-pc,addr=$ip"
    if ($LASTEXITCODE) { throw 'Unable to verify effective config' }
    foreach ($line in @('passwordauthentication no','permittty no','disableforwarding yes',
        'authenticationmethods publickey','permittunnel no',"allowusers $UserName@$ip")) {
        if ($effective -notcontains $line) { throw "Missing $line" }
    }
    if (!($effective -match '^forcecommand .*PiServer/gaming-power.ps1$') -or
        !($effective -match '^authorizedkeysfile .*/ssh/piserver_shutdown_keys$')) {
        throw 'Missing command or public key restriction'
    }
}
try {
    [IO.File]::WriteAllText($config, [IO.File]::ReadAllText($candidate), [Text.Encoding]::ASCII)
    Restart-Service sshd
    Start-Sleep -Seconds 1
    if ((Get-Service sshd).Status -ne 'Running') { throw 'sshd did not restart' }
} catch {
    [IO.File]::WriteAllText($config, $old, [Text.Encoding]::ASCII)
    Restart-Service sshd
    throw
}
Write-Output "sshd $Phase OK"
$effective | Where-Object { $_ -match '^(allowusers|forcecommand|disableforwarding|authorizedkeysfile|permittty|authenticationmethods|passwordauthentication) ' }
