#requires -Version 5.1
<#
Build script for DosimeterHost (Windows x64).

Creates a local Python 3.12 build environment, runs the tests, builds an
onedir PyInstaller distribution into a versioned folder and packs it into a
ZIP archive. Other versions in dist\ are left untouched (a currently running
EXE cannot be overwritten on Windows).

Usage:
  powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
  powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1 -SkipInstall
#>
[CmdletBinding()]
param(
    [switch]$SkipInstall
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $root

$venv = Join-Path $root '.venv-build'
$python = Join-Path $venv 'Scripts\python.exe'

if (-not (Test-Path -LiteralPath $python)) {
    Write-Host 'Creating Python 3.12 virtual environment...'
    $pyLauncher = Get-Command 'py' -ErrorAction SilentlyContinue
    if ($pyLauncher) {
        & py -3.12 -m venv $venv
    } else {
        & python -m venv $venv
    }
    if ($LASTEXITCODE -ne 0) {
        throw 'Could not create the virtual environment. Install Python 3.12 x64 with tkinter.'
    }
}

$hasPackages = $false
& $python -c 'import PyInstaller, pytest, serial, tkinter' 2>$null
if ($LASTEXITCODE -eq 0) {
    $hasPackages = $true
}

if (-not $hasPackages) {
    if ($SkipInstall) {
        throw 'Build dependencies are missing and -SkipInstall was specified.'
    }
    Write-Host 'Installing build dependencies...'
    & $python -m pip install --disable-pip-version-check -r (Join-Path $root 'requirements-build.txt')
    if ($LASTEXITCODE -ne 0) {
        throw 'pip install failed. Check the network connection and PyPI access.'
    }
}

Write-Host 'Running tests...'
& $python -m pytest -q (Join-Path $root 'tests')
if ($LASTEXITCODE -ne 0) {
    throw 'Tests failed; the build was not started.'
}

$version = (& $python -c "import sys; sys.path.insert(0, '.'); from dosimeter_host import __version__; print(__version__)").Trim()
if ($LASTEXITCODE -ne 0 -or -not $version) {
    throw 'Could not read the application version.'
}

$dist = Join-Path $root 'dist'
$work = Join-Path $root 'build'
$stage = Join-Path $work 'dist'
$bundle = Join-Path $dist ("DosimeterHost-$version")
$archive = Join-Path $dist ("DosimeterHost-$version-win64.zip")

foreach ($target in @($bundle, $work, $archive)) {
    if (Test-Path -LiteralPath $target) {
        $resolved = (Resolve-Path -LiteralPath $target).Path
        if (-not $resolved.StartsWith($root, [System.StringComparison]::OrdinalIgnoreCase)) {
            throw "Refusing to remove a path outside the windows/ directory: $resolved"
        }
        try {
            Remove-Item -LiteralPath $resolved -Recurse -Force -ErrorAction Stop
        } catch {
            throw "Could not remove $resolved. Close the running DosimeterHost/widget or unpack the ZIP first, then retry. $($_.Exception.Message)"
        }
    }
}
New-Item -ItemType Directory -Force -Path $dist | Out-Null

Write-Host 'Building DosimeterHost.exe...'
& $python -m PyInstaller `
    --noconfirm --clean --onedir --windowed `
    --name DosimeterHost `
    --icon (Join-Path $root 'assets\dosimeter.ico') `
    --add-data "$(Join-Path $root 'assets\dosimeter.ico');assets" `
    --version-file (Join-Path $root 'tools\version_info.txt') `
    --hidden-import serial.tools.list_ports_windows `
    --distpath $stage --workpath $work --specpath $work --paths $root `
    (Join-Path $root 'run_dosimeter.py')
if ($LASTEXITCODE -ne 0) {
    throw 'PyInstaller build failed.'
}

$built = Join-Path $stage 'DosimeterHost'
if (-not (Test-Path -LiteralPath (Join-Path $built 'DosimeterHost.exe'))) {
    throw 'PyInstaller finished without creating DosimeterHost.exe.'
}
Move-Item -LiteralPath $built -Destination $bundle

try {
    Compress-Archive -LiteralPath $bundle -DestinationPath $archive -Force -ErrorAction Stop
} catch {
    throw "Could not create the ZIP archive: $($_.Exception.Message)"
}
if (-not (Test-Path -LiteralPath $archive)) {
    throw 'Could not create the ZIP archive.'
}

Write-Host ''
Write-Host "EXE:   $(Join-Path $bundle 'DosimeterHost.exe')"
Write-Host "ZIP:   $archive"
Write-Host 'Build complete.'
