@echo off
setlocal
set "PS=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
set "LOGIN_SCRIPT=%~dp0disable-gaming-autologon.ps1"
echo Conferma la richiesta di Windows per disattivare Autologon di gaming.
"%PS%" -NoProfile -Command "$ErrorActionPreference='Stop'; $p=Start-Process -FilePath (Join-Path $PSHOME 'powershell.exe') -ArgumentList ('-NoProfile -ExecutionPolicy Bypass -File '+[char]34+$env:LOGIN_SCRIPT+[char]34) -Verb RunAs -WindowStyle Hidden -Wait -PassThru; if ($p.ExitCode -ne 0) {throw 'Verificare Autologon e la rimozione della password salvata.'}; if ((Get-ItemPropertyValue 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon' -Name AutoAdminLogon) -ne '0') {throw 'Autologon ancora attivo'}"
if errorlevel 1 goto failed
echo Autologon disattivato. Verifica del watcher per %USERNAME%...
"%PS%" -NoProfile -ExecutionPolicy Bypass -File "%~dp0install-window-watcher.ps1"
if errorlevel 1 goto failed
echo Al prossimo riavvio apri Desktop da Moonlight e accedi a Windows.
pause
exit /b 0
:failed
echo Configurazione incompleta. Controlla il messaggio prima di riavviare.
pause
exit /b 1
