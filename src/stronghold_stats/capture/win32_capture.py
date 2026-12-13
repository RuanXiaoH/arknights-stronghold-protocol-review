"""Read-only MaaFramework Win32 capture wrapper for Arknights PC client.

Strictly read-only: uses MaaWin32InputMethodEnum.Null (no input injection),
no memory reads, no process hooks, and no global keyboard hooks.
"""

from __future__ import annotations

import ctypes
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image

PREFERRED_SCREENCAP_ORDER = (
    "FramePool",
    "PrintWindow",
    "DXGI_DesktopDup_Window",
    "ScreenDC",
    "GDI",
)

ARKNIGHTS_KEYWORDS = ("明日方舟", "arknights")
UNITY_WINDOW_CLASS = "UnityWndClass"
EXACT_ARKNIGHTS_TITLES = ("明日方舟", "arknights")
NON_GAME_WINDOW_CLASSES = (
    "Chrome_WidgetWin_1",
    "Chrome_WidgetWin_0",
    "MozillaWindowClass",
    "ApplicationFrameWindow",
    "CabinetWClass",
    "ConsoleWindowClass",
    "CASCADIA_HOSTING_WINDOW_CLASS",
)


@dataclass(slots=True)
class WindowInfo:
    """Desktop window metadata."""

    hwnd: int
    title: str
    class_name: str


@dataclass(slots=True)
class FrameDiagnostics:
    """Basic image quality and black-screen diagnostics for a captured frame."""

    width: int
    height: int
    aspect_ratio: float
    mean_luma: float
    non_black_ratio: float
    is_black: bool


@dataclass(slots=True)
class ProbeResult:
    """Benchmark outcome for one MaaFramework Win32 screencap method."""

    method_name: str
    succeeded: bool
    latency_ms: float
    diagnostics: FrameDiagnostics | None = None
    error: str | None = None
    image: np.ndarray | None = None


def _hwnd_to_int(raw: Any) -> int:
    if raw is None:
        return 0
    if isinstance(raw, ctypes.c_void_p):
        return int(raw.value or 0)
    return int(raw)


def _init_maa_toolkit(user_path: Path | None = None) -> None:
    from maa.toolkit import Toolkit

    target = user_path or (Path.cwd() / ".maa_cache")
    target.mkdir(parents=True, exist_ok=True)
    Toolkit.init_option(str(target))


def list_visible_windows(user_path: Path | None = None) -> list[WindowInfo]:
    """Enumerate desktop windows via MaaFramework Toolkit."""
    from maa.toolkit import Toolkit

    _init_maa_toolkit(user_path)
    raw_windows = Toolkit.find_desktop_windows()
    result: list[WindowInfo] = []
    for win in raw_windows:
        hwnd = _hwnd_to_int(getattr(win, "hwnd", 0))
        title = str(getattr(win, "window_name", "") or "").strip()
        class_name = str(getattr(win, "class_name", "") or "").strip()
        if hwnd and (title or class_name):
            result.append(WindowInfo(hwnd=hwnd, title=title, class_name=class_name))
    return result


def find_arknights_windows(
    windows: list[WindowInfo] | None = None,
    title_filter: str | None = None,
) -> list[WindowInfo]:
    """Find Arknights PC client windows from a desktop window list.

    Strictly prefers UnityWndClass and excludes Chromium/IDE/browser windows
    during default auto-discovery (e.g. 'arknights - Cursor').
    """
    source = windows if windows is not None else list_visible_windows()
    if title_filter:
        needle = title_filter.strip().lower()
        matched = [w for w in source if needle in w.title.lower()]
        matched.sort(key=lambda w: (w.class_name != UNITY_WINDOW_CLASS, w.title.lower() != needle))
        return matched

    tier1: list[WindowInfo] = []
    tier2: list[WindowInfo] = []
    for win in source:
        lowered = win.title.strip().lower()
        is_exact = lowered in EXACT_ARKNIGHTS_TITLES
        has_kw = any(kw in lowered for kw in ARKNIGHTS_KEYWORDS)
        if win.class_name == UNITY_WINDOW_CLASS and (is_exact or has_kw):
            tier1.append(win)
        elif is_exact and win.class_name not in NON_GAME_WINDOW_CLASSES:
            tier2.append(win)

    if tier1:
        tier1.sort(key=lambda w: w.title.strip().lower() not in EXACT_ARKNIGHTS_TITLES)
        return tier1
    return tier2


def frame_diff_score(prev_bgr: np.ndarray, curr_bgr: np.ndarray) -> float:
    """Compute mean absolute grayscale pixel diff (0..255) on 160x90 thumbnails."""
    if prev_bgr is None or curr_bgr is None or prev_bgr.size == 0 or curr_bgr.size == 0:
        return 255.0
    p_gray = (
        cv2.cvtColor(prev_bgr[:, :, :3], cv2.COLOR_BGR2GRAY)
        if prev_bgr.ndim == 3 and prev_bgr.shape[2] >= 3
        else prev_bgr
    )
    c_gray = (
        cv2.cvtColor(curr_bgr[:, :, :3], cv2.COLOR_BGR2GRAY)
        if curr_bgr.ndim == 3 and curr_bgr.shape[2] >= 3
        else curr_bgr
    )
    p_small = cv2.resize(p_gray, (160, 90), interpolation=cv2.INTER_AREA)
    c_small = cv2.resize(c_gray, (160, 90), interpolation=cv2.INTER_AREA)
    return float(np.mean(np.abs(p_small.astype(np.float32) - c_small.astype(np.float32))))


def analyze_frame(bgr: np.ndarray) -> FrameDiagnostics:
    """Compute resolution, luminance, and black-screen heuristic for a BGR frame."""
    if bgr is None or bgr.size == 0 or bgr.ndim < 2:
        return FrameDiagnostics(
            width=0,
            height=0,
            aspect_ratio=0.0,
            mean_luma=0.0,
            non_black_ratio=0.0,
            is_black=True,
        )

    height, width = int(bgr.shape[0]), int(bgr.shape[1])
    if bgr.ndim == 3 and bgr.shape[2] >= 3:
        gray = cv2.cvtColor(bgr[:, :, :3], cv2.COLOR_BGR2GRAY)
    else:
        gray = bgr

    mean_luma = float(np.mean(gray))
    non_black_ratio = float(np.count_nonzero(gray > 8)) / float(gray.size)
    aspect_ratio = round(width / height, 4) if height > 0 else 0.0
    is_black = bool(mean_luma < 2.0 or non_black_ratio < 0.01)
    return FrameDiagnostics(
        width=width,
        height=height,
        aspect_ratio=aspect_ratio,
        mean_luma=round(mean_luma, 2),
        non_black_ratio=round(non_black_ratio, 4),
        is_black=is_black,
    )


def save_raw_png(bgr: np.ndarray, path: Path) -> Path:
    """Save a BGR numpy image to PNG safely (supports Windows Unicode paths)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    ok, buf = cv2.imencode(".png", bgr)
    if not ok:
        raise RuntimeError(f"Failed to encode PNG for {path}")
    path.write_bytes(buf.tobytes())
    return path


def save_snapshot_webp(
    bgr: np.ndarray,
    path: Path,
    max_width: int = 1280,
    quality: int = 82,
) -> Path:
    """Save a lightweight WebP snapshot (converts BGR to RGB and optionally downscales)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if bgr.ndim == 3 and bgr.shape[2] >= 3:
        rgb = cv2.cvtColor(bgr[:, :, :3], cv2.COLOR_BGR2RGB)
    else:
        rgb = bgr
    img = Image.fromarray(rgb)
    if max_width > 0 and img.width > max_width:
        new_h = max(1, int(round(img.height * (max_width / img.width))))
        img = img.resize((max_width, new_h), Image.Resampling.LANCZOS)
    img.save(path, format="WEBP", quality=quality)
    return path


def available_screencap_methods() -> list[tuple[str, int]]:
    """Resolve preferred Win32 screencap enum members from installed maafw."""
    from maa.define import MaaWin32ScreencapMethodEnum

    methods: list[tuple[str, int]] = []
    for name in PREFERRED_SCREENCAP_ORDER:
        if hasattr(MaaWin32ScreencapMethodEnum, name):
            methods.append((name, int(getattr(MaaWin32ScreencapMethodEnum, name))))
    return methods


class ArknightsCapture:
    """Read-only Win32 screen capturer for Arknights.exe via MaaFramework."""

    def __init__(self, user_path: Path | None = None) -> None:
        self._user_path = user_path
        self._controller: Any = None
        self._method_name: str | None = None
        self._hwnd: int = 0

    @property
    def method_name(self) -> str | None:
        return self._method_name

    @property
    def hwnd(self) -> int:
        return self._hwnd

    def _create_controller(self, hwnd: int, method_enum_val: int) -> Any:
        from maa.controller import Win32Controller
        from maa.define import MaaWin32InputMethodEnum

        _init_maa_toolkit(self._user_path)
        passive_input = int(getattr(MaaWin32InputMethodEnum, "SendMessage", 2))
        controller = Win32Controller(
            hWnd=int(hwnd),
            screencap_method=method_enum_val,
            mouse_method=passive_input,
            keyboard_method=passive_input,
        )
        return controller

    def probe_methods(self, hwnd: int) -> list[ProbeResult]:
        """Benchmark all available Win32 screencap methods on the given HWND."""
        results: list[ProbeResult] = []
        for name, enum_val in available_screencap_methods():
            t0 = time.perf_counter()
            try:
                ctrl = self._create_controller(hwnd, enum_val)
                conn_job = ctrl.post_connection().wait()
                if not getattr(conn_job, "succeeded", False):
                    elapsed = (time.perf_counter() - t0) * 1000.0
                    results.append(
                        ProbeResult(
                            method_name=name,
                            succeeded=False,
                            latency_ms=round(elapsed, 1),
                            error="post_connection failed",
                        )
                    )
                    continue

                if hasattr(ctrl, "set_screenshot_use_raw_size"):
                    ctrl.set_screenshot_use_raw_size(True)

                cap_job = ctrl.post_screencap().wait()
                elapsed = (time.perf_counter() - t0) * 1000.0
                if not getattr(cap_job, "succeeded", False):
                    results.append(
                        ProbeResult(
                            method_name=name,
                            succeeded=False,
                            latency_ms=round(elapsed, 1),
                            error="post_screencap failed",
                        )
                    )
                    continue

                img = ctrl.cached_image
                if img is None or getattr(img, "size", 0) == 0:
                    results.append(
                        ProbeResult(
                            method_name=name,
                            succeeded=False,
                            latency_ms=round(elapsed, 1),
                            error="cached_image was empty",
                        )
                    )
                    continue

                diag = analyze_frame(img)
                results.append(
                    ProbeResult(
                        method_name=name,
                        succeeded=True,
                        latency_ms=round(elapsed, 1),
                        diagnostics=diag,
                        image=img,
                    )
                )
            except Exception as exc:  # pragma: no cover - runtime Win32 errors
                elapsed = (time.perf_counter() - t0) * 1000.0
                results.append(
                    ProbeResult(
                        method_name=name,
                        succeeded=False,
                        latency_ms=round(elapsed, 1),
                        error=str(exc),
                    )
                )
        return results

    def connect(self, hwnd: int, method_name: str | None = None) -> str:
        """Connect to HWND using the requested method or auto-select the best working one."""
        methods = dict(available_screencap_methods())
        if method_name and method_name.lower() != "auto":
            if method_name not in methods:
                raise ValueError(
                    f"Unsupported capture method '{method_name}'. Available: {list(methods)}"
                )
            ctrl = self._create_controller(hwnd, methods[method_name])
            conn = ctrl.post_connection().wait()
            if not getattr(conn, "succeeded", False):
                raise RuntimeError(f"Failed to connect with {method_name} to HWND {hwnd}")
            if hasattr(ctrl, "set_screenshot_use_raw_size"):
                ctrl.set_screenshot_use_raw_size(True)
            self._controller = ctrl
            self._method_name = method_name
            self._hwnd = int(hwnd)
            return method_name

        # Auto mode: pick first non-black working method
        probes = self.probe_methods(hwnd)
        best = next(
            (p for p in probes if p.succeeded and p.diagnostics and not p.diagnostics.is_black),
            None,
        )
        if best is None:
            best = next((p for p in probes if p.succeeded), None)
        if best is None:
            errors = "; ".join(f"{p.method_name}: {p.error}" for p in probes)
            raise RuntimeError(f"No working capture method for HWND {hwnd}: {errors}")

        return self.connect(hwnd, best.method_name)

    def grab(self) -> np.ndarray:
        """Capture one BGR frame from the connected window."""
        if self._controller is None:
            raise RuntimeError("Capture controller is not connected")
        job = self._controller.post_screencap().wait()
        if not getattr(job, "succeeded", False):
            raise RuntimeError(f"Screencap failed using {self._method_name}")
        img = self._controller.cached_image
        if img is None or getattr(img, "size", 0) == 0:
            raise RuntimeError("Captured empty frame")
        return img
