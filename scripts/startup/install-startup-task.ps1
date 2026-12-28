$ErrorActionPreference = 'Stop'
$parts = $PSScriptRoot -split '\\'
if ($parts.Count -lt 5 -or $parts[2] -notin @('wsl.localhost', 'wsl$')) {
    throw 'Run this script from the WSL repository share.'
}
$distro = $parts[3].Replace("'", "''")
$launch = (Join-Path $PSScriptRoot 'start-environment.ps1').Replace("'", "''")
# Start WSL before accessing its UNC share during Windows sign-in.
$bootstrap = @(
    ('& "$env:WINDIR\System32\wsl.exe" -d ''{0}'' -- true' -f $distro)
    'if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }'
    ('& ''{0}''' -f $launch)
    'exit $LASTEXITCODE'
) -join [Environment]::NewLine
$encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($bootstrap))
$user = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument ("-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -EncodedCommand " + $encoded)
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $user
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 5 -RestartInterval (New-TimeSpan -Minutes 1)
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName 'ML Environment Startup' -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Force | Out-Null
Get-ScheduledTask -TaskName 'ML Environment Startup' | Select-Object TaskName,State
