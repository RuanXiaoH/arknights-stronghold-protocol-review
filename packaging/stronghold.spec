# PyInstaller spec for the release build. Build with packaging\build_exe.ps1.
# One-folder build: dist\<folder>\卫戍协议复盘.exe plus its _internal folder.
#
# STRONGHOLD_EDITION=full (default): everything, screenshot recognition included.
# STRONGHOLD_EDITION=lite: network capture + Skland only. OpenCV, MAA, the OCR
# engines and numpy are left out; the app notices and hides screenshot options.
# The data folder (database, captures, logs, Skland login) is created next to
# the exe on first run and is never part of the build.

from pathlib import Path

import os

from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = Path(SPECPATH).parent
SRC = ROOT / "src"
WEB = SRC / "stronghold_stats" / "ui" / "web"

EDITION = os.environ.get("STRONGHOLD_EDITION", "full")
LITE = EDITION == "lite"
FOLDER = "卫戍协议复盘-正式版" if LITE else "卫戍协议复盘-备用版"

# Only the screenshot recogniser uses these.
SCREENSHOT_PACKAGES = ["cv2", "numpy", "maa", "rapidocr_onnxruntime", "onnxruntime", "shapely",
                       "pyclipper", "live_watch"]
SCREENSHOT_MODULES = ("stronghold_stats.capture", "stronghold_stats.vision", "stronghold_stats.tracker")

datas = [(str(WEB), "stronghold_stats/ui/web")]
binaries = []
hiddenimports = ["pystray._win32"] + ([] if LITE else ["live_watch"])
hiddenimports += [m for m in collect_submodules("stronghold_stats")
                  if not (LITE and m.startswith(SCREENSHOT_MODULES))]
hiddenimports += collect_submodules("webview")

# Packages that ship native libraries or model files.
native = ["webview", "clr_loader", "pythonnet"]
if not LITE:
    native += ["maa", "rapidocr_onnxruntime", "onnxruntime"]
for pkg in native:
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
    excludes=["pytest", "tkinter", "matplotlib"] + (SCREENSHOT_PACKAGES if LITE else []),
    noarchive=False,
)

# Never needed: OpenCV's video I/O (ffmpeg), and the DirectX GPU-inference
# libraries of MAA (we use MAA only to grab the game window; OCR is rapidocr on
# the CPU). MAA's own onnxruntime/fastdeploy/webgpu DLLs must stay: MaaFramework
# imports them at load time. DirectML is delay-loaded and dxcompiler/dxil are
# only loaded for GPU inference.
UNUSED = ("opencv_videoio_ffmpeg", "directml", "dxcompiler", "dxil")
a.binaries = [b for b in a.binaries if not Path(b[0]).name.lower().startswith(UNUSED)]
a.datas = [d for d in a.datas if not Path(d[0]).name.lower().startswith(UNUSED)]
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
coll = COLLECT(exe, a.binaries, a.datas, name=FOLDER)
