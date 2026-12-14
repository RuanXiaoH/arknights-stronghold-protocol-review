"""Which release this is: the full build, or the lite build without screenshot recognition.

The lite build leaves out OpenCV, MAA and the OCR engines (about four fifths of
the package). Nothing is configured: if those libraries are missing, screenshot
recognition is simply unavailable and only network capture + Skland remain.
"""
from __future__ import annotations

from functools import lru_cache
from importlib.util import find_spec

SCREENSHOT_PACKAGES = ("cv2", "numpy", "maa", "rapidocr_onnxruntime")


@lru_cache(maxsize=1)
def screenshot_available() -> bool:
    return all(find_spec(name) is not None for name in SCREENSHOT_PACKAGES)


def edition() -> str:
    return "full" if screenshot_available() else "lite"


LITE_NO_SCREENSHOT = "此版本（精简版）不含截图识别，需要请下载完整版"
