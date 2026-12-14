import threading
import time
from pathlib import Path
from types import SimpleNamespace

from stronghold_stats.settings import save_settings
from stronghold_stats.ui import background
from stronghold_stats.ui.background import BackgroundRecorder


class FakeSession:
    def __init__(self, fail=None):
        self.current = None
        self.fail = fail
        self.starts = 0

    def start(self):
        if self.fail:
            raise RuntimeError(self.fail)
        self.starts += 1
        recorder = SimpleNamespace(settled_at=None, writer=SimpleNamespace(packets=0))
        self.current = (None, recorder)


class FakeApi:
    def __init__(self, tmp: Path, session: FakeSession):
        self.settings_file = tmp / "app_settings.json"
        self._recording = session
        self._capture_lock = threading.RLock()
        self.db = SimpleNamespace(db_path=tmp / "x.db", snapshots_dir=tmp / "snaps")
        self.stopped = 0
        self.problem = ""

    def _stop_recording(self, problems=None):
        self.stopped += 1
        self._recording.current = None
        if self.problem and problems is not None:
            problems.append(self.problem)
            return []
        return ["net_1"]

    def get_skland_status(self):
        return {"configured": False}


class FakeWatcher:
    def __init__(self):
        self.returncode = None
        self.terminated = False

    def poll(self):
        return self.returncode

    def terminate(self):
        self.terminated = True
        self.returncode = 0

    def wait(self, timeout=None):
        return 0


def make(tmp_path, settings, session=None, game=True):
    save_settings(tmp_path / "app_settings.json", settings)
    api = FakeApi(tmp_path, session or FakeSession())
    watchers = []

    def spawn():
        watchers.append(FakeWatcher())
        return watchers[-1]

    seen = []
    bg = BackgroundRecorder(api, game_running=lambda: game, spawn_watcher=spawn,
                            on_new_match=seen.append)
    bg.seen = seen
    return api, bg, watchers


def test_nothing_runs_before_a_mode_is_chosen(tmp_path):
    api, bg, watchers = make(tmp_path, {})
    bg.tick()
    assert bg.active == "" and not watchers and api._recording.starts == 0


def test_network_mode_records_and_rotates_after_settle(tmp_path, monkeypatch):
    api, bg, watchers = make(tmp_path, {"capture_mode": "network", "network_capture_enabled": True})
    bg.tick()
    assert bg.active == "network" and api._recording.starts == 1 and not watchers

    monkeypatch.setattr(background, "SETTLE_GRACE_SEC", 0)
    api._recording.current[1].settled_at = time.monotonic()
    bg.tick()  # settled: stop + import
    assert api.stopped == 1 and bg.import_seq == 1 and bg.last_import_ids == ["net_1"]
    assert bg.seen == ["net_1"]
    bg.tick()  # fresh recording for the next match
    assert api._recording.starts == 2


def test_network_rotates_when_game_exits(tmp_path):
    api, bg, _ = make(tmp_path, {"capture_mode": "network", "network_capture_enabled": True}, game=False)
    bg.tick()
    api._recording.current[1].writer.packets = 10
    bg._last_game_check = 0
    bg.tick()
    assert api.stopped == 1


def test_network_failure_falls_back_to_screenshot(tmp_path):
    api, bg, watchers = make(
        tmp_path,
        {"capture_mode": "network", "network_capture_enabled": True},
        session=FakeSession(fail="未检测到 Npcap"),
    )
    bg.tick()
    assert bg.active == "screenshot" and len(watchers) == 1
    assert "Npcap" in bg.fallback_reason


def test_screenshot_mode_restarts_dead_watcher_and_stops_on_switch(tmp_path):
    api, bg, watchers = make(tmp_path, {"capture_mode": "screenshot"})
    bg.tick()
    assert bg.active == "screenshot" and len(watchers) == 1
    watchers[0].returncode = 1
    bg.tick()
    assert len(watchers) == 2 and "退出" in bg.error

    save_settings(api.settings_file, {"capture_mode": "network", "network_capture_enabled": True})
    bg.tick()
    assert bg.active == "network" and watchers[1].terminated


def test_screenshot_mode_reports_matches_the_watcher_saved(tmp_path):
    api, bg, _ = make(tmp_path, {"capture_mode": "screenshot"})
    markers = iter([("1:1", "a"), ("1:1", "a"), ("2:2", "b")])
    api.latest_match_marker = lambda: next(markers)
    bg.tick()  # first look only remembers the marker
    bg.tick()
    assert bg.seen == []
    bg.tick()
    assert bg.seen == ["b"]


def test_bad_decode_switches_to_screenshot_for_the_session(tmp_path, monkeypatch):
    api, bg, watchers = make(tmp_path, {"capture_mode": "network", "network_capture_enabled": True})
    monkeypatch.setattr(background, "SETTLE_GRACE_SEC", 0)
    bg.tick()
    api.problem = "解析出错 40/300 条消息"
    api._recording.current[1].settled_at = time.monotonic()
    bg.tick()  # import rejects the match
    assert bg.import_seq == 0 and bg.seen == []
    bg.tick()
    assert bg.active == "screenshot" and len(watchers) == 1
    assert "版本更新" in bg.fallback_reason and api._recording.starts == 1


def test_capture_errors_are_explained():
    class NpcapMissing(RuntimeError):
        pass

    assert "没有安装 Npcap" in background._explain(NpcapMissing("x"))
    assert "管理员" in background._explain(RuntimeError("没有可用于抓包的网卡"))
    assert background._explain(RuntimeError("别的错误")) == "别的错误"


def test_lite_build_never_starts_the_screenshot_watcher(tmp_path):
    api, bg, watchers = make(tmp_path, {"capture_mode": "screenshot"})
    api.latest_match_marker = lambda: ("0:0", "")
    bg.screenshot_ok = False
    bg.tick()
    assert not watchers and bg.active == "" and "精简版" in bg.fallback_reason
    assert bg.status()["screenshot_available"] is False
    # network failing does not fall back to screenshots either
    save_settings(api.settings_file, {"capture_mode": "network", "network_capture_enabled": True})
    api._recording.fail = "denied"
    bg._network_failed_at = 0
    bg.tick()
    assert not watchers and bg.active == ""
