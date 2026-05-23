param(
    [string]$PythonExe = "python",
    [switch]$OneFile
)

$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

$icon = Join-Path $root "assets\codex-viewer.ico"
$main = Join-Path $root "codex_session_viewer.py"

if (-not (Test-Path $icon)) {
    Write-Host "Icon file not found. Generating icon assets first..."
    & $PythonExe (Join-Path $root "generate_icon_assets.py")
}

try {
    & $PythonExe -m PyInstaller --version | Out-Null
} catch {
    Write-Error "PyInstaller is not installed in this Python environment. Run: $PythonExe -m pip install pyinstaller"
}

$args = @(
    "-m", "PyInstaller",
    "--noconfirm",
    "--clean",
    "--windowed",
    "--name", "CodexSessionViewer",
    "--icon", $icon,
    "--add-data", "assets;assets"
)

if ($OneFile) {
    $args += "--onefile"
} else {
    $args += "--onedir"
}

$args += $main

& $PythonExe @args

Write-Host ""
Write-Host "Build completed."
Write-Host "Output directory:"
if ($OneFile) {
    Write-Host (Join-Path $root "dist")
} else {
    Write-Host (Join-Path $root "dist\CodexSessionViewer")
}
