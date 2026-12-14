"""Close-to-tray behaviour for the review window.

Closing the window either exits, hides it to the notification area (tray),
or asks first, depending on the `close_behavior` setting. While hidden the
background recorder keeps running; when a match finishes and
`auto_popup_after_match` is on, the window comes back on that match.
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any

from stronghold_stats.settings import load_settings

ICON_FILE = Path(__file__).resolve().parent / "web" / "assets" / "brand" / "app_icon.png"
TITLE = "卫戍协议复盘"


class WindowController:
    def __init__(self, api: Any) -> None:
        self.api = api
        self.window: Any = None
        self.hidden = False
        self.quitting = False
        self._tray: Any = None
        self._tray_lock = threading.Lock()

    def attach(self, window: Any) -> None:
        self.window = window
        window.events.closing += self._on_closing
        threading.Thread(target=self._watch_show_requests, name="show-requests", daemon=True).start()

    def _watch_show_requests(self) -> None:
        """A second launch leaves a request file: bring this window forward instead."""
        from stronghold_stats.ui.environment import SHOW_REQUEST

        request = self.api.db.db_path.parent / SHOW_REQUEST
        request.unlink(missing_ok=True)
        while not self.quitting:
            if request.exists():
                request.unlink(missing_ok=True)
                self._logged(self.show)()
            time.sleep(0.5)

    # ---------- closing ----------

    def _on_closing(self) -> bool | None:
        if self.quitting:
            return None
        behavior = load_settings(self.api.settings_file).get("close_behavior", "ask")
        if behavior == "exit":
            self.quitting = True
            self._stop_tray()
            return None
        if behavior == "tray":
            threading.Thread(target=self._logged(self.hide_to_tray), daemon=True).start()
        else:  # ask in the page; it answers through StatsApi.close_choice
            threading.Thread(
                target=lambda: self._js("window.SH && window.SH.closePrompt && window.SH.closePrompt()"),
                daemon=True,
            ).start()
        return False  # keep the window

    def _logged(self, fn):
        """Run fn, writing any error to data/logs/app.log (no console in the exe)."""
        def run(*args):
            try:
                fn(*args)
            except Exception:
                import traceback

                from stronghold_stats.ui.environment import log_error

                log_error(self.api.db.db_path.parent / "logs", traceback.format_exc())
        return run

    def choose(self, choice: str) -> None:
        if choice == "tray":
            self.hide_to_tray()
        elif choice == "exit":
            self.quit()

    def quit(self) -> None:
        self.quitting = True
        self._stop_tray()
        if self.window is not None:
            self.window.destroy()

    # ---------- tray ----------

    def tray_available(self) -> bool:
        try:
            import pystray  # noqa: F401
        except ImportError:
            return False
        return True

    def hide_to_tray(self) -> None:
        if not self._start_tray():
            # No tray support installed: minimise instead so recording keeps going.
            self.window.minimize()
            self.hidden = True
            return
        self.hidden = True
        self.window.hide()

    def show(self, match_id: str = "") -> None:
        if self.window is None:
            return
        self.window.show()
        # pywebview's restore() forces the normal size and loses a maximised
        # window; SW_RESTORE only un-minimises, back to whatever it was before.
        hwnd = self._hwnd()
        if hwnd:
            import ctypes

            user32 = ctypes.windll.user32
            if user32.IsIconic(hwnd):
                user32.ShowWindow(hwnd, 9)  # SW_RESTORE
            user32.SetForegroundWindow(hwnd)
        self.hidden = False
        if match_id:
            self._js(f"location.hash = '#/matches/' + encodeURIComponent({json.dumps(match_id)})")

    def _hwnd(self) -> int:
        try:
            return int(self.window.native.Handle.ToInt64())
        except Exception:
            return 0

    def _start_tray(self) -> bool:
        with self._tray_lock:
            if self._tray is not None:
                return True
            try:
                import pystray
                from PIL import Image
            except ImportError:
                return False
            try:
                image = Image.open(ICON_FILE)
            except OSError:
                image = Image.new("RGB", (64, 64), (255, 204, 0))
            menu = pystray.Menu(
                pystray.MenuItem("打开复盘窗口", lambda: self.show(), default=True),
                pystray.MenuItem("退出", lambda: self.quit()),
            )
            self._tray = pystray.Icon("stronghold_review", image, f"{TITLE} · 后台记录中", menu)
            self._tray.run_detached()
            return True

    def _stop_tray(self) -> None:
        with self._tray_lock:
            tray, self._tray = self._tray, None
        if tray is not None:
            try:
                tray.stop()
            except Exception:
                pass

    # ---------- new match ----------

    def on_new_match(self, match_id: str) -> None:
        """Background recorder saw a finished match."""
        if not match_id or self.window is None:
            return
        if not load_settings(self.api.settings_file).get("auto_popup_after_match", True):
            return
        if self.hidden:
            self.show(match_id)

    def _js(self, script: str) -> None:
        try:
            self.window.evaluate_js(script)
        except Exception:
            pass
