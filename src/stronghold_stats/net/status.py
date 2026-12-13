"""Environment check shown on the settings page before network capture is used."""

from __future__ import annotations

from typing import Any

from .npcap import NPCAP_DOWNLOAD_URL, Npcap, NpcapError, NpcapMissing, npcap_installed


def capture_status() -> dict[str, Any]:
    status: dict[str, Any] = {
        "npcap_installed": npcap_installed(),
        "npcap_version": "",
        "npcap_download_url": NPCAP_DOWNLOAD_URL,
        "adapter_count": 0,
        "psutil_available": False,
        "game_running": False,
        "error": "",
    }
    if status["npcap_installed"]:
        try:
            lib = Npcap()
            status["npcap_version"] = lib.version()
            status["adapter_count"] = sum(1 for a in lib.adapters() if a.is_active)
        except (NpcapMissing, NpcapError, OSError) as exc:
            status["error"] = str(exc)
    try:
        import psutil  # noqa: F401
    except ImportError:
        status["error"] = status["error"] or "缺少 psutil 依赖，请执行 pip install psutil"
    else:
        from .sockets import game_process_running

        status["psutil_available"] = True
        status["game_running"] = game_process_running()
    status["ready"] = bool(status["npcap_installed"] and status["psutil_available"] and not status["error"])
    return status
