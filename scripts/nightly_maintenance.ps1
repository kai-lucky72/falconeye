$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$RepoRoot = Split-Path -Parent $PSScriptRoot
$VenvPython = Join-Path $RepoRoot "venv\Scripts\python.exe"
$Installer = Join-Path $PSScriptRoot "install_requirements_with_retry.ps1"
$SmokeTest = Join-Path $PSScriptRoot "smoke_test.py"
$LogDir = Join-Path $RepoRoot "logs"
$LogFile = Join-Path $LogDir "nightly-maintenance.log"

New-Item -ItemType Directory -Path $LogDir -Force | Out-Null

function Write-Log {
    param([string]$Message)
    $stamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    $line = "[$stamp] $Message"
    Write-Host $line
    Add-Content -Path $LogFile -Value $line
}

Push-Location $RepoRoot
try {
    Write-Log "Nightly maintenance started."

    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $Installer
    if ($LASTEXITCODE -ne 0) {
        throw "Requirement installation step failed with exit code $LASTEXITCODE."
    }

    Write-Log "Running smoke test."
    & $VenvPython $SmokeTest
    if ($LASTEXITCODE -ne 0) {
        throw "Smoke test failed with exit code $LASTEXITCODE."
    }

    $FaceDb = Join-Path $RepoRoot "data\db\face_db.npz"
    if (Test-Path $FaceDb) {
        Write-Log "Face database detected. Launching pc_vision.main."
        Start-Process -FilePath $VenvPython `
            -ArgumentList "-m", "pc_vision.main" `
            -WorkingDirectory $RepoRoot `
            -WindowStyle Hidden
    }
    else {
        Write-Log "Face database not found, so pc_vision.main was not launched."
    }

    Write-Log "Nightly maintenance completed."
    exit 0
}
catch {
    Write-Log "Nightly maintenance failed: $($_.Exception.Message)"
    exit 1
}
finally {
    Pop-Location
}
