<#
.SYNOPSIS
    Build the Voxcribe Windows one-folder distribution.

.DESCRIPTION
    Uses the project virtual environment and the checked-in PyInstaller spec.
    The output is dist\Voxcribe\Voxcribe.exe with its runtime files.

    Run from any directory:
        powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1
#>
param(
    [string]$Python = ".venv\Scripts\python.exe",
    [switch]$SkipChecks,
    [switch]$SkipTests
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Push-Location $root
try {
    if (-not (Test-Path $Python)) {
        throw "Python not found at $Python. Create the virtual environment and install the project first."
    }

    if (-not $SkipChecks) {
        & $Python -m ruff check .
        if ($LASTEXITCODE -ne 0) { throw "Ruff check failed" }
        & $Python -m ruff format --check .
        if ($LASTEXITCODE -ne 0) { throw "Ruff format check failed" }
    }

    if (-not $SkipTests) {
        & $Python -m pytest
        if ($LASTEXITCODE -ne 0) { throw "Tests failed" }
    }

    & $Python -m PyInstaller --noconfirm --clean packaging\voxcribe.spec
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

    $output = Join-Path $root "dist\Voxcribe\Voxcribe.exe"
    if (-not (Test-Path $output)) {
        throw "Build finished without $output"
    }
    $sizeMb = [math]::Round(((Get-ChildItem (Join-Path $root "dist\Voxcribe") -Recurse |
        Measure-Object -Property Length -Sum).Sum / 1MB), 1)
    Write-Host "Built $output ($sizeMb MB)"
}
finally {
    Pop-Location
}
