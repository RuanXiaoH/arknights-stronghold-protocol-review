"""Record matches in the background while the review window is open.

The data source follows the `capture_mode` chosen in the setup guide:

* ``network``: keep an Npcap recording running. When a match settles (or the
  game exits mid-recording) the pcap is closed, imported, and a fresh
  recording starts for the next match.
* ``screenshot``: run the screenshot watcher (``tools/live_watch.py``) as a
  hidden child process; it writes finished matches to the database itself.

If network capture cannot start (no Npcap, no permission, ...), the screenshot
watcher takes over and the reason is reported to the UI. The lite build has no
screenshot recognition: there nothing takes over, and the reason is reported.
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from stronghold_stats.edition import LITE_NO_SCREENSHOT, screenshot_available
from stronghold_stats.settings import load_settings

ROOT = Path(__file__).resolve().parents[3]
LIVE_WATCH = ROOT / "tools" / "live_watch.py"

POLL_SEC = 2.0
SETTLE_GRACE_SEC = 6.0  # keep recording briefly after settle for trailing frames
GAME_CHECK_SEC = 10.0
RETRY_NETWORK_SEC = 60.0


class BackgroundRecorder:
    def __init__(
        self,
        api: Any,
        *,
        game_running: Callable[[], bool] | None = None,
        spawn_watcher: Callable[[], subprocess.Popen] | None = None,
        on_new_match: Callable[[str], None] | None = None,
        screenshot_ok: bool | None = None,
    ) -> None:
        self.api = api
        self.screenshot_ok = screenshot_available() if screenshot_ok is None else screenshot_ok
        self._game_running = game_running or _game_running
        self._spawn_watcher = spawn_watcher or self._default_spawn
        self._on_new_match = on_new_match
        self._db_marker: str | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._watcher: subprocess.Popen | None = None
        self._network_failed_at = 0.0
        self._last_game_check = 0.0
        self.active = ""  # "network" | "screenshot" | ""
        self.fallback_reason = ""
        self.import_seq = 0
        self.refresh_seq = 0  # bumped by imports and by the post-match Skland sync
        self.last_import_ids: list[str] = []
        self.last_import_at = ""
        self.error = ""
        # set when a recording decoded badly (game update?); network stays off
        # for the rest of this session so no wrong data gets written
        self.protocol_problem = ""

    # ---------- lifecycle ----------

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="bg-recorder", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=10)
        self._stop_watcher()
        self._finish_network()
        self.active = ""

    def status(self) -> dict[str, Any]:
        return {
            "active": self.active,
            "fallback_reason": self.fallback_reason,
            "import_seq": self.import_seq,
            "refresh_seq": self.refresh_seq,
            "last_import_ids": list(self.last_import_ids),
            "last_import_at": self.last_import_at,
            "error": self.error,
            "protocol_problem": self.protocol_problem,
            "screenshot_available": self.screenshot_ok,
        }

    # ---------- loop ----------

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception as exc:  # keep the window alive whatever happens here
                self.error = str(exc)
            self._stop.wait(POLL_SEC)

    def tick(self) -> None:
        settings = load_settings(self.api.settings_file)
        mode = settings.get("capture_mode") or ""
        if mode == "network" and settings.get("network_capture_enabled"):
            if self.protocol_problem:
                self.fallback_reason = (
                    f"游戏数据格式可能已随版本更新而变化（{self.protocol_problem}），"
                    + ("本次已改用截图识别，" if self.screenshot_ok else "本次已暂停自动记录，")
                    + "有问题的对局没有写入。录制文件已保留，工具更新后可重新导入。"
                )
                self._ensure_watcher()
                self._check_screenshot_match()
                return
            if self._ensure_network():
                self._stop_watcher()
                self._db_marker = None
                self.fallback_reason = ""
                self.active = "network"
                self._rotate_if_done()
                return
            self._ensure_watcher()
            self._check_screenshot_match()
        elif mode == "screenshot":
            self.fallback_reason = "" if self.screenshot_ok else LITE_NO_SCREENSHOT
            self._finish_network()
            self._ensure_watcher()
            self._check_screenshot_match()
        else:
            self.fallback_reason = ""
            self._finish_network()
            self._stop_watcher()
            self._db_marker = None
            self.active = ""

    # ---------- network capture ----------

    def _ensure_network(self) -> bool:
        session = self.api._recording
        if session.current:
            return True
        if self._network_failed_at and time.monotonic() - self._network_failed_at < RETRY_NETWORK_SEC:
            return False
        try:
            with self.api._capture_lock:
                if not session.current:
                    session.start()
            self._network_failed_at = 0.0
            return True
        except Exception as exc:
            self._network_failed_at = time.monotonic()
            self.fallback_reason = f"网络抓包无法启动，已改用截图识别：{_explain(exc)}"
            return False

    def _rotate_if_done(self) -> None:
        session = self.api._recording
        if not session.current:
            return
        recorder = session.current[1]
        settled = recorder.settled_at
        if settled is not None and time.monotonic() - settled >= SETTLE_GRACE_SEC:
            self._import_and_restart()
            return
        now = time.monotonic()
        if now - self._last_game_check >= GAME_CHECK_SEC:
            self._last_game_check = now
            if recorder.writer.packets and not self._game_running():
                self._import_and_restart()

    def _check_screenshot_match(self) -> None:
        """The screenshot watcher writes to the db itself; notice new rows."""
        marker_fn = getattr(self.api, "latest_match_marker", None)
        if marker_fn is None:
            return
        marker, latest = marker_fn()
        if self._db_marker is not None and marker != self._db_marker:
            self._notify_new(latest)
        self._db_marker = marker

    def _notify_new(self, match_id: str) -> None:
        if self._on_new_match and match_id:
            try:
                self._on_new_match(match_id)
            except Exception as exc:
                self.error = str(exc)

    def _import_and_restart(self) -> None:
        problems: list[str] = []
        ids = self.api._stop_recording(problems)
        if problems:
            self.protocol_problem = "；".join(problems)
        if ids:
            self._announce(ids)
            self._notify_new(ids[-1])
            self._sync_skland_later()
        # the next tick starts a fresh recording

    def _finish_network(self) -> None:
        if not self.api._recording.current:
            return
        problems: list[str] = []
        ids = self.api._stop_recording(problems)
        if problems:
            self.protocol_problem = "；".join(problems)
        if ids:
            self._announce(ids)

    def _announce(self, ids: list[str]) -> None:
        with self._lock:
            self.import_seq += 1
            self.refresh_seq += 1
            self.last_import_ids = list(ids)
            self.last_import_at = datetime.now().isoformat(timespec="seconds")

    def _sync_skland_later(self) -> None:
        settings = load_settings(self.api.settings_file)
        if not settings.get("skland_auto_sync_after_match"):
            return
        if not self.api.get_skland_status().get("configured"):
            return
        wait = int(settings.get("skland_sync_wait_sec", 8))

        def run() -> None:
            if self._stop.wait(wait):
                return
            res = self.api.sync_skland()
            if res.get("ok"):
                with self._lock:
                    self.refresh_seq += 1

        threading.Thread(target=run, name="bg-skland", daemon=True).start()

    # ---------- screenshot watcher ----------

    def _default_spawn(self) -> subprocess.Popen:
        log_dir = self.api.db.db_path.parent / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        log = open(log_dir / "live_watch.log", "a", encoding="utf-8")
        log.write(f"\n===== {datetime.now():%Y-%m-%d %H:%M:%S} 截图识别启动 =====\n")
        log.flush()
        data = self.api.db.db_path.parent
        watch_args = [
            "--continuous", "--no-popup",
            "--db", str(self.api.db.db_path),
            "--snapshots", str(self.api.db.snapshots_dir),
            "--auth-file", str(data / "skland_auth.json"),
            "--cache-file", str(data / "skland_resource_cache.json"),
        ]
        if getattr(sys, "frozen", False):  # release exe runs the watcher itself
            cmd = [sys.executable, "--watch", *watch_args]
            cwd = Path(sys.executable).parent
        else:
            python = Path(sys.executable)
            # Prefer the console-less interpreter so no black window pops up.
            if python.name.lower() == "python.exe" and (python.parent / "pythonw.exe").is_file():
                python = python.parent / "pythonw.exe"
            cmd = [str(python), str(LIVE_WATCH), *watch_args]
            cwd = ROOT
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1",
                   STRONGHOLD_WATCH_LOG=str(log_dir / "live_watch.log"))
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            return subprocess.Popen(
                cmd, cwd=str(cwd), stdout=log, stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL, env=env, creationflags=flags,
            )
        finally:
            log.close()  # the child keeps its own handle

    def _ensure_watcher(self) -> None:
        if not self.screenshot_ok:  # lite build: nothing to fall back to
            self.active = ""
            return
        w = self._watcher
        if w is not None and w.poll() is None:
            self.active = "screenshot"
            return
        if w is not None:
            self.error = f"截图识别进程已退出（代码 {w.returncode}），正在重启，详见 data/logs/live_watch.log"
        self._watcher = self._spawn_watcher()
        self.active = "screenshot"

    def _stop_watcher(self) -> None:
        w, self._watcher = self._watcher, None
        if w is None or w.poll() is not None:
            return
        w.terminate()
        try:
            w.wait(timeout=5)
        except subprocess.TimeoutExpired:
            w.kill()


def _explain(exc: Exception) -> str:
    """Turn capture start errors into something a player can act on."""
    text = str(exc)
    if type(exc).__name__ == "NpcapMissing":
        return "没有安装 Npcap（设置页有下载地址）"
    if "没有可用于抓包的网卡" in text or "denied" in text.lower() or "拒绝" in text:
        return (
            "Npcap 拒绝访问网卡。可能安装时勾选了「仅限管理员使用」：请重新安装 Npcap 并取消"
            "「Restrict Npcap driver's access to Administrators only」，或右键以管理员身份运行本工具"
        )
    return text


def _game_running() -> bool:
    try:
        from stronghold_stats.net.sockets import game_process_running
    except ImportError:
        return True
    return game_process_running()
