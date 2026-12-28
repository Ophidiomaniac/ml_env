$ErrorActionPreference = 'Stop'
$parts = $PSScriptRoot -split '\\'
if ($parts.Count -lt 5 -or $parts[2] -notin @('wsl.localhost', 'wsl$')) {
    throw 'Run this script from the WSL repository share.'
}
$distro = $parts[3]
$linuxDir = '/' + ($parts[4..($parts.Length-1)] -join '/')
$dockerDesktop = Join-Path $env:ProgramFiles 'Docker\Docker\Docker Desktop.exe'
if (-not (Get-Process -Name 'Docker Desktop' -ErrorAction SilentlyContinue)) {
    if (Test-Path -LiteralPath $dockerDesktop) {
        Start-Process -FilePath $dockerDesktop -WindowStyle Hidden
    } else {
        throw 'Docker Desktop was not found.'
    }
}
& "$env:WINDIR\System32\wsl.exe" -d $distro -- bash "$linuxDir/start-environment.sh"
exit $LASTEXITCODE
