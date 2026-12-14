"""Start-up checks that must not stop the app with a bare traceback.

The window runs under pythonw (no console), so problems are shown in a
native message box and written to data/logs/app.log.
"""

from __future__ import annotations

import ctypes
import sys
import traceback
import webbrowser
from datetime import datetime
from pathlib import Path

WEBVIEW2_DOWNLOAD_URL = "https://developer.microsoft.com/microsoft-edge/webview2/"
_WEBVIEW2_CLIENT = r"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
TITLE = "卫戍协议复盘"

MB_OK = 0x0
MB_YESNO = 0x4
MB_ICONERROR = 0x10
MB_ICONWARNING = 0x30
IDYES = 6


def webview2_version() -> str:
    """Installed Microsoft Edge WebView2 Runtime version, or "" when missing."""
    if sys.platform != "win32":
        return "n/a"
    import winreg

    places = (
        (winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\WOW6432Node\\" + _WEBVIEW2_CLIENT),
        (winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\" + _WEBVIEW2_CLIENT),
        (winreg.HKEY_CURRENT_USER, "Software\\" + _WEBVIEW2_CLIENT),
    )
    for root, path in places:
        try:
            with winreg.OpenKey(root, path) as key:
                version = str(winreg.QueryValueEx(key, "pv")[0] or "")
        except OSError:
            continue
        if version and version != "0.0.0.0":
            return version
    return ""


def message_box(text: str, flags: int = MB_OK | MB_ICONERROR) -> int:
    if sys.platform != "win32":
        print(text, file=sys.stderr)
        return 0
    return ctypes.windll.user32.MessageBoxW(None, text, TITLE, flags)


def log_error(log_dir: Path, text: str) -> Path:
    log_dir.mkdir(parents=True, exist_ok=True)
    path = log_dir / "app.log"
    with open(path, "a", encoding="utf-8") as f:
        f.write(f"\n===== {datetime.now():%Y-%m-%d %H:%M:%S} =====\n{text}\n")
    return path


def require_webview2() -> bool:
    """True when the window can be shown; otherwise explain and offer the download."""
    if webview2_version():
        return True
    answer = message_box(
        "没有检测到 Microsoft Edge WebView2 运行时，复盘窗口需要它才能显示。\n\n"
        "Windows 10/11 通常自带；如果被卸载了，可以从微软官网免费安装（选 Evergreen Bootstrapper）。\n\n"
        "现在打开下载页面吗？",
        MB_YESNO | MB_ICONWARNING,
    )
    if answer == IDYES:
        webbrowser.open(WEBVIEW2_DOWNLOAD_URL)
    return False


def report_crash(log_dir: Path) -> None:
    path = log_error(log_dir, traceback.format_exc())
    message_box(f"复盘窗口意外退出。\n\n错误详情已保存到：\n{path}")


# ---------- single instance ----------

_MUTEX_NAME = "Local\\StrongholdReviewWindow"
_ERROR_ALREADY_EXISTS = 183
_mutex_handle = None
SHOW_REQUEST = "show_window.request"


def claim_single_instance(data_dir: Path, name: str = _MUTEX_NAME) -> bool:
    """True for the first copy. A second copy asks the first to show its window."""
    global _mutex_handle
    if sys.platform != "win32":
        return True
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
    handle = kernel32.CreateMutexW(None, False, name)
    if handle and ctypes.get_last_error() != _ERROR_ALREADY_EXISTS:
        _mutex_handle = handle  # held for the life of the process
        return True
    if handle:
        kernel32.CloseHandle(ctypes.c_void_p(handle))
    try:
        data_dir.mkdir(parents=True, exist_ok=True)
        (data_dir / SHOW_REQUEST).write_text(datetime.now().isoformat(), encoding="utf-8")
    except OSError:
        pass
    return False
