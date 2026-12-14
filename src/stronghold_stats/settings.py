"""Persistent user settings for the Stronghold Protocol review tool."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

DEFAULT_SETTINGS: dict[str, Any] = {
    "enable_hover_tooltip": True,
    "auto_popup_after_match": True,
    "skland_auto_sync_after_match": True,
    "skland_sync_wait_sec": 8,
    "skland_auto_sync_on_launch": False,
    "network_capture_enabled": False,
    # "" until the first-run guide picks one; "network" or "screenshot" afterwards.
    "capture_mode": "",
    "onboarding_done": False,
    # what closing the window does: ask each time, hide to the tray, or exit
    "close_behavior": "ask",
}

CAPTURE_MODES = ("", "network", "screenshot")
CLOSE_BEHAVIORS = ("ask", "tray", "exit")


def _to_bool(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        s = value.strip().lower()
        if s in ("1", "true", "yes", "on"):
            return True
        if s in ("0", "false", "no", "off"):
            return False
    return default


def _to_int_clamped(value: Any, default: int, lo: int, hi: int) -> int:
    try:
        iv = int(value)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, iv))


def _to_choice(value: Any, default: str, choices: tuple[str, ...]) -> str:
    s = str(value).strip().lower() if isinstance(value, str) else default
    return s if s in choices else default


def normalize_settings(raw: dict[str, Any] | None) -> dict[str, Any]:
    """Return a clean settings dict merged over defaults with validated types."""
    src = raw if isinstance(raw, dict) else {}
    return {
        "enable_hover_tooltip": _to_bool(
            src.get("enable_hover_tooltip"),
            DEFAULT_SETTINGS["enable_hover_tooltip"],
        ),
        "auto_popup_after_match": _to_bool(
            src.get("auto_popup_after_match"),
            DEFAULT_SETTINGS["auto_popup_after_match"],
        ),
        "skland_auto_sync_after_match": _to_bool(
            src.get("skland_auto_sync_after_match"),
            DEFAULT_SETTINGS["skland_auto_sync_after_match"],
        ),
        "skland_sync_wait_sec": _to_int_clamped(
            src.get("skland_sync_wait_sec"),
            DEFAULT_SETTINGS["skland_sync_wait_sec"],
            0,
            60,
        ),
        "skland_auto_sync_on_launch": _to_bool(
            src.get("skland_auto_sync_on_launch"),
            DEFAULT_SETTINGS["skland_auto_sync_on_launch"],
        ),
        "network_capture_enabled": _to_bool(
            src.get("network_capture_enabled"),
            DEFAULT_SETTINGS["network_capture_enabled"],
        ),
        "capture_mode": _to_choice(
            src.get("capture_mode"), DEFAULT_SETTINGS["capture_mode"], CAPTURE_MODES
        ),
        "onboarding_done": _to_bool(
            src.get("onboarding_done"),
            DEFAULT_SETTINGS["onboarding_done"],
        ),
        "close_behavior": _to_choice(
            src.get("close_behavior"), DEFAULT_SETTINGS["close_behavior"], CLOSE_BEHAVIORS
        ),
    }


def load_settings(path: Path) -> dict[str, Any]:
    """Load settings from JSON file (returns defaults if missing or invalid)."""
    p = Path(path)
    if not p.is_file():
        return dict(DEFAULT_SETTINGS)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return normalize_settings(data if isinstance(data, dict) else None)
    except (OSError, json.JSONDecodeError):
        return dict(DEFAULT_SETTINGS)


def save_settings(path: Path, patch: dict[str, Any] | None) -> dict[str, Any]:
    """Merge a partial update into persisted settings and write to disk."""
    p = Path(path)
    current = load_settings(p)
    if isinstance(patch, dict):
        merged = {**current, **patch}
    else:
        merged = current
    clean = normalize_settings(merged)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(clean, ensure_ascii=False, indent=2), encoding="utf-8")
    return clean
