"""Read-only Win32 screen capture utilities backed by MaaFramework."""

from .win32_capture import (
    ArknightsCapture,
    FrameDiagnostics,
    ProbeResult,
    WindowInfo,
    analyze_frame,
    find_arknights_windows,
    frame_diff_score,
    list_visible_windows,
    save_raw_png,
    save_snapshot_webp,
)

__all__ = [
    "ArknightsCapture",
    "FrameDiagnostics",
    "ProbeResult",
    "WindowInfo",
    "analyze_frame",
    "find_arknights_windows",
    "frame_diff_score",
    "list_visible_windows",
    "save_raw_png",
    "save_snapshot_webp",
]
