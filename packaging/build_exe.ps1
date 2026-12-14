# Build the release folder: dist\卫戍协议复盘\卫戍协议复盘.exe
# Run from the repository root:  powershell -ExecutionPolicy Bypass -File packaging\build_exe.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$py = Join-Path $root ".venv\Scripts\python.exe"

& $py -m PyInstaller --version | Out-Null
if ($LASTEXITCODE -ne 0) { throw "PyInstaller is not installed in .venv (pip install pyinstaller)" }

# Exe and tray icon: the 卫 brand mark from the top-left of the UI.
& $py packaging\make_icon.py
if ($LASTEXITCODE -ne 0) { throw "icon generation failed" }

# PyInstaller empties the output folder, and the app keeps its records in data\ there.
$out = Join-Path $root "dist\卫戍协议复盘"
$keep = Join-Path $root "dist\data_kept"
if (Test-Path (Join-Path $out "data")) {
    if (Test-Path $keep) { throw "dist\data_kept already exists: restore it to $out\data first" }
    New-Item -ItemType Directory -Force (Split-Path $keep) | Out-Null
    Move-Item (Join-Path $out "data") $keep
}
try {
    & $py -m PyInstaller --noconfirm --clean --distpath dist --workpath build packaging\stronghold.spec
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }
} finally {
    if (Test-Path $keep) { Move-Item $keep (Join-Path $out "data") }
}

$size = (Get-ChildItem $out -Recurse | Measure-Object Length -Sum).Sum / 1MB
Write-Host ("Built {0} ({1:N0} MB)" -f $out, $size)
