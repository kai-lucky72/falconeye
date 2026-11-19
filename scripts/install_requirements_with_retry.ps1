$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$RepoRoot = Split-Path -Parent $PSScriptRoot
$VenvPython = Join-Path $RepoRoot "venv\Scripts\python.exe"
$Requirements = Join-Path $RepoRoot "requirements.txt"
$LogDir = Join-Path $RepoRoot "logs"
$LogFile = Join-Path $LogDir "nightly-install.log"

New-Item -ItemType Directory -Path $LogDir -Force | Out-Null

function Write-Log {
    param([string]$Message)
    $stamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    $line = "[$stamp] $Message"
    Write-Host $line
    Add-Content -Path $LogFile -Value $line
}

if (-not (Test-Path $VenvPython)) {
    throw "Missing venv Python: $VenvPython"
}

Push-Location $RepoRoot
try {
    Write-Log "Starting requirement installation check."
    & $VenvPython -m pip install --default-timeout 3600 --retries 100 --progress-bar off -r $Requirements
    Write-Log "Requirement install command finished successfully."
    exit 0
}
catch {
    Write-Log "Requirement install failed: $($_.Exception.Message)"
    exit 1
}
finally {
    Pop-Location
}
