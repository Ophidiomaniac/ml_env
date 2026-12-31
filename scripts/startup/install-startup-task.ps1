$ErrorActionPreference = 'Stop'
$parts = $PSScriptRoot -split '\\'
if ($parts.Count -lt 8 -or $parts[2] -notin @('wsl.localhost', 'wsl$')) {
    throw 'Run this script from the WSL repository share.'
}
$distro = $parts[3]
$linuxRoot = '/' + ($parts[4..($parts.Length - 3)] -join '/')
if ($distro -notmatch '^[A-Za-z0-9_. -]+$' -or $linuxRoot -match '["'']') {
    throw 'Unsupported characters in the WSL distribution or repository path.'
}

# The task must start from a local Windows path before WSL's UNC share exists.
$localDir = Join-Path $env:LOCALAPPDATA 'ML-Environment'
New-Item -ItemType Directory -Path $localDir -Force | Out-Null
$launcher = Join-Path $localDir 'start-environment.ps1'
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'start-environment.ps1') -Destination $launcher -Force
$user = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$powershell = Join-Path $env:WINDIR 'System32\WindowsPowerShell\v1.0\powershell.exe'
$arguments = '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "{0}" -Distro "{1}" -LinuxRoot "{2}"' -f $launcher, $distro, $linuxRoot
$action = New-ScheduledTaskAction -Execute $powershell -Argument $arguments -WorkingDirectory $localDir
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $user
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 10 -RestartInterval (New-TimeSpan -Minutes 1)
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName 'ML Environment Startup' -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Force | Out-Null
Get-ScheduledTask -TaskName 'ML Environment Startup' | Select-Object TaskName, State
