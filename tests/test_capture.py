"""Unit tests for capture utilities, frame diagnostics, and image serialization."""

from pathlib import Path

import numpy as np
from PIL import Image

from stronghold_stats.capture import (
    WindowInfo,
    analyze_frame,
    find_arknights_windows,
    frame_diff_score,
    save_raw_png,
    save_snapshot_webp,
)


def test_find_arknights_windows_matching():
    windows = [
        WindowInfo(hwnd=100, title="arknights - Cursor", class_name="Chrome_WidgetWin_1"),
        WindowInfo(hwnd=150, title="Arknights 卫戍协议辅助工具调研 - ar...", class_name="Chrome_WidgetWin_1"),
        WindowInfo(hwnd=200, title="明日方舟", class_name="UnityWndClass"),
        WindowInfo(hwnd=300, title="Arknights - Dev", class_name="UnityWndClass"),
    ]
    found = find_arknights_windows(windows=windows)
    assert [w.hwnd for w in found] == [200, 300]

    filtered = find_arknights_windows(windows=windows, title_filter="明日方舟")
    assert [w.hwnd for w in filtered] == [200]


def test_find_arknights_windows_ignores_ide_and_browser_only():
    ide_only = [
        WindowInfo(hwnd=100, title="arknights - Cursor", class_name="Chrome_WidgetWin_1"),
        WindowInfo(hwnd=150, title="Arknights", class_name="Chrome_WidgetWin_1"),
    ]
    assert find_arknights_windows(windows=ide_only) == []


def test_frame_diff_score():
    a = np.full((720, 1280, 3), 40, dtype=np.uint8)
    b = np.full((720, 1280, 3), 40, dtype=np.uint8)
    c = np.full((720, 1280, 3), 90, dtype=np.uint8)
    assert frame_diff_score(a, b) == 0.0
    assert frame_diff_score(a, c) > 40.0


def test_analyze_frame_black_vs_normal():
    black = np.zeros((720, 1280, 3), dtype=np.uint8)
    diag_black = analyze_frame(black)
    assert diag_black.width == 1280
    assert diag_black.height == 720
    assert diag_black.is_black is True

    bright = np.full((1080, 1920, 3), 120, dtype=np.uint8)
    diag_bright = analyze_frame(bright)
    assert diag_bright.width == 1920
    assert diag_bright.height == 1080
    assert diag_bright.aspect_ratio == round(1920 / 1080, 4)
    assert diag_bright.is_black is False
    assert diag_bright.non_black_ratio == 1.0


def test_save_png_and_webp_bgr_to_rgb(tmp_path: Path):
    # Pure red in BGR is (0, 0, 255)
    bgr = np.zeros((1080, 1920, 3), dtype=np.uint8)
    bgr[:, :] = (0, 0, 255)

    png_path = save_raw_png(bgr, tmp_path / "中文目录" / "frame.png")
    assert png_path.is_file()

    webp_path = save_snapshot_webp(
        bgr, tmp_path / "中文目录" / "snap.webp", max_width=960, quality=85
    )
    assert webp_path.is_file()
    with Image.open(webp_path) as img:
        assert img.size == (960, 540)
        r, g, b = img.convert("RGB").getpixel((10, 10))
        assert r > 230 and g < 25 and b < 25
