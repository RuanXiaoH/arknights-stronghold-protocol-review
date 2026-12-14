# Build the release folder: dist\卫戍协议复盘\卫戍协议复盘.exe
# Run from the repository root:  powershell -ExecutionPolicy Bypass -File packaging\build_exe.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$py = Join-Path $root ".venv\Scripts\python.exe"

& $py -m PyInstaller --version | Out-Null
if ($LASTEXITCODE -ne 0) { throw "PyInstaller is not installed in .venv (pip install pyinstaller)" }

# Windows icon from the season icon in the web assets.
& $py -c "from PIL import Image; Image.open(r'src/stronghold_stats/ui/web/assets/game/season/icon.png').save(r'packaging/icon.ico', sizes=[(16,16),(32,32),(48,48),(64,64),(128,128),(256,256)])"

& $py -m PyInstaller --noconfirm --clean --distpath dist --workpath build packaging\stronghold.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

$out = Join-Path $root "dist\卫戍协议复盘"
$size = (Get-ChildItem $out -Recurse | Measure-Object Length -Sum).Sum / 1MB
Write-Host ("Built {0} ({1:N0} MB)" -f $out, $size)
