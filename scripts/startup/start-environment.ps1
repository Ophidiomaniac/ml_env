param(
    [string]$Distro = '',
    [string]$LinuxRoot = ''
)

$ErrorActionPreference = 'Stop'
$logDir = Join-Path $env:LOCALAPPDATA 'ML-Environment'
New-Item -ItemType Directory -Path $logDir -Force | Out-Null
$logFile = Join-Path $logDir 'startup-windows.log'

function Write-StartupLog([string]$Message) {
    Add-Content -LiteralPath $logFile -Encoding UTF8 -Value "$(Get-Date -Format o) $Message"
}

try {
    if (-not $Distro -or -not $LinuxRoot) {
        $parts = $PSScriptRoot -split '\\'
        if ($parts.Count -lt 8 -or $parts[2] -notin @('wsl.localhost', 'wsl$')) {
            throw 'Supply Distro and LinuxRoot or run from the WSL repository share.'
        }
        $Distro = $parts[3]
        $LinuxRoot = '/' + ($parts[4..($parts.Length - 3)] -join '/')
    }
    Write-StartupLog "Starting environment for $Distro at $LinuxRoot"
    $dockerDesktop = Join-Path $env:ProgramFiles 'Docker\Docker\Docker Desktop.exe'
    if (-not (Get-Process -Name 'Docker Desktop' -ErrorAction SilentlyContinue)) {
        if (Test-Path -LiteralPath $dockerDesktop) {
            Start-Process -FilePath $dockerDesktop -WindowStyle Hidden
            Write-StartupLog 'Requested Docker Desktop startup.'
        } else {
            Write-StartupLog 'Docker Desktop executable was not found.'
        }
    }

    $wsl = Join-Path $env:WINDIR 'System32\wsl.exe'
    $ready = $false
    for ($attempt = 1; $attempt -le 60; $attempt++) {
        # WSL can be unavailable briefly during Windows sign-in.
        $ErrorActionPreference = 'Continue'
        & $wsl -d $Distro -- true 2>&1 | ForEach-Object { Write-StartupLog "$_" }
        $result = $LASTEXITCODE
        $ErrorActionPreference = 'Stop'
        if ($result -eq 0) { $ready = $true; break }
        Write-StartupLog "WSL attempt $attempt failed with exit code $result."
        Start-Sleep -Seconds 5
    }
    if (-not $ready) { throw 'WSL did not become ready.' }

    Write-StartupLog 'WSL ready. Launching Linux startup.'
    $ErrorActionPreference = 'Continue'
    & $wsl -d $Distro -- bash "$LinuxRoot/scripts/startup/start-environment.sh" 2>&1 |
        ForEach-Object { Write-StartupLog "$_" }
    $result = $LASTEXITCODE
    Write-StartupLog "Linux startup exited with code $result."
    exit $result
} catch {
    Write-StartupLog "Startup failed: $($_.Exception.Message)"
    exit 1
}
