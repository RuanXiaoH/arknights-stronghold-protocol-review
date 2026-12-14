# PyInstaller spec for the release build. Build with packaging\build_exe.ps1.
# One-folder build: dist\卫戍协议复盘\卫戍协议复盘.exe plus its _internal folder.
# The data folder (database, captures, logs, Skland login) is created next to
# the exe on first run and is never part of the build.

from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = Path(SPECPATH).parent
SRC = ROOT / "src"
WEB = SRC / "stronghold_stats" / "ui" / "web"

datas = [(str(WEB), "stronghold_stats/ui/web")]
binaries = []
hiddenimports = ["live_watch", "pystray._win32"]
hiddenimports += collect_submodules("stronghold_stats")
hiddenimports += collect_submodules("webview")

# Packages that ship native libraries or model files.
for pkg in ("maa", "rapidocr_onnxruntime", "onnxruntime", "webview", "clr_loader", "pythonnet"):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h

a = Analysis(
    [str(SRC / "stronghold_stats" / "app_main.py")],
    pathex=[str(SRC), str(ROOT / "tools")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["pytest", "tkinter", "matplotlib"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="卫戍协议复盘",
    console=False,  # no black console window
    icon=str(ROOT / "packaging" / "icon.ico"),
)
coll = COLLECT(exe, a.binaries, a.datas, name="卫戍协议复盘")
