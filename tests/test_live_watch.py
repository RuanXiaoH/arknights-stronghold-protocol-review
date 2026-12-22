"""Unit tests for tools/live_watch.py KillAuditCollector and Boss-bar X/Y parsing."""

from __future__ import annotations

import importlib.util
import threading
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from stronghold_stats.models import MatchRecord, RoundRecord
from stronghold_stats.skland import SklandClient
from stronghold_stats.skland.client import SklandRoleNotFoundError
from stronghold_stats.storage import MatchDatabase
from stronghold_stats.ui import StatsApi
from stronghold_stats.ui.background import BackgroundRecorder
from stronghold_stats.vision import FrameObservation, FrameParser, GamePhase

ROOT = Path(__file__).resolve().parents[1]
SAMPLE_R14_BOSS = ROOT / "samples" / "session_20261206_124804" / "1990_auto_1fps_133031_712.png"


def _load_live_watch_module():
    spec = importlib.util.spec_from_file_location("live_watch", ROOT / "tools" / "live_watch.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize("reject_b_history", [False, True])
def test_selected_skland_role_is_used_for_manual_and_after_match_sync(tmp_path, monkeypatch, reject_b_history):
    mod = _load_live_watch_module()
    monkeypatch.delenv("SKLAND_CRED", raising=False)
    official = {"uid": "1001", "nickName": "官服博士", "channelName": "官服", "channelMasterId": "1"}
    bilibili = {"uid": "2002", "nickName": "B 服博士", "channelName": "B 服", "channelMasterId": "2"}
    bindings = [official, bilibili]
    history_roles = []
    career_uids = []

    def request(self, _method, path, **kwargs):
        if path.endswith("/binding"):
            return {"list": [{"appCode": "arknights", "defaultUid": official["uid"], "bindingList": bindings}]}
        if path.endswith("/resource"):
            assert "extra_headers" not in kwargs
            return {"versionInfo": {"seasonId": "act3autochess", "versionId": "v1"}}
        if path.endswith("/history-log"):
            role_key = kwargs["extra_headers"]["sk-game-role"]
            history_roles.append(role_key)
            if reject_b_history and role_key == "1_2002_0":
                raise SklandRoleNotFoundError("未查询到游戏角色", http_status=403, code=10001)
            return {"records": []}
        if path.endswith("/garrison/info"):
            uid = kwargs["params"]["uid"]
            career_uids.append(uid)
            role = official if uid == official["uid"] else bilibili
            return {
                "gameUserInfo": {"name": role["nickName"]},
                "career": {"totalSingleBattleCnt": 1},
                "history": {"records": [{
                    "id": "bilibili_game", "activityId": "act3autochess", "modeType": "SINGLE",
                    "gameStartTs": "1796999999", "gameEndTs": "1797000050",
                }] if uid == bilibili["uid"] else []},
            }
        pytest.fail(f"Unexpected request: {path}")

    monkeypatch.setattr(SklandClient, "_request_json", request)
    db = MatchDatabase(tmp_path / "stats.db", tmp_path / "snapshots")
    db.init_db()
    api = StatsApi(db)
    local_match = MatchRecord(match_id="local", started_at="2026-12-07 15:00:00")
    cred = "synthetic-test-cred"

    listed = api.list_skland_roles(cred)
    assert [(r["nick_name"], r["channel_name"], r["uid"]) for r in listed["roles"]] == [
        ("官服博士", "官服", "1001"), ("B 服博士", "B 服", "2002"),
    ]
    assert not api.auth_file.exists()
    assert not api.save_skland_credentials(cred)["ok"]
    assert not api.save_skland_credentials(cred, "2002", "1")["ok"]
    assert not api.auth_file.exists()

    assert api.save_skland_credentials(cred, "2002", "2")["ok"]
    synced = api.sync_skland()
    assert synced["career"]["player_name"] == "B 服博士"
    assert synced["total_records"] == int(reject_b_history)
    assert bool(db.get_match("skland_bilibili_game")) is reject_b_history
    assert api.list_skland_roles()["ok"]

    def switch_during_settlement(_wait):
        assert api.save_skland_credentials("", "1001", "1")["ok"]
        assert api.get_career() is None

    monkeypatch.setattr(mod, "time", SimpleNamespace(sleep=switch_during_settlement))
    mod._sync_after_match(local_match, db, auth_file=api.auth_file, cache_file=api.cache_file, wait_sec=1)
    assert api.get_career()["player_name"] == "官服博士"
    assert history_roles == ["1_2002_0", "1_1001_0"]
    assert career_uids == ["2002", "1001"]

    assert api.save_skland_credentials("", "2002", "2")["ok"]
    api.update_settings({"skland_sync_wait_sec": 0})
    completed = threading.Event()
    sync_skland = api.sync_skland
    auto_result = {}

    def sync_in_background():
        try:
            auto_result.update(sync_skland())
            return auto_result
        finally:
            completed.set()

    monkeypatch.setattr(api, "sync_skland", sync_in_background)
    BackgroundRecorder(api)._sync_skland_later()
    assert completed.wait(5)
    assert auto_result["ok"]
    assert history_roles == ["1_2002_0", "1_1001_0", "1_2002_0"]
    assert career_uids == ["2002", "1001", "2002"]

    bindings.remove(bilibili)
    assert not sync_skland()["ok"]
    assert history_roles == ["1_2002_0", "1_1001_0", "1_2002_0"]


def test_kill_audit_collector_summary_and_joint_defense():
    mod = _load_live_watch_module()
    collector = mod.KillAuditCollector()

    # Populate locked totals directly + verify joint defense counting
    collector.normal_round_totals = {1: 5, 2: 6, 3: 9, 4: 9}
    collector.boss_round_totals = {14: 73, 15: 169}
    dummy = np.zeros((100, 100, 3), dtype=np.uint8)
    collector.observe(dummy, FrameObservation(phase=GamePhase.JOINT_DEFENSE), 4, parser=None)
    collector.observe(dummy, FrameObservation(phase=GamePhase.JOINT_DEFENSE), 4, parser=None)
    collector.observe(dummy, FrameObservation(phase=GamePhase.JOINT_DEFENSE), 6, parser=None)

    match = MatchRecord(
        match_id="m1",
        started_at="2026-12-07 15:00:00",
        kill_count=100,
        rounds=[
            RoundRecord(round_num=1, leaked_count=0),
            RoundRecord(round_num=4, leaked_count=2),
            RoundRecord(round_num=14, leaked_count=5),  # excluded from R1..R13 leaks
        ],
    )
    summary = collector.build_summary(match)
    assert summary["normal_enemy_total"] == 29
    assert summary["total_leaked_r1_13"] == 2
    assert summary["estimated_normal_kills"] == 27
    assert summary["boss_enemy_total"] == 242
    assert summary["joint_defense_rounds"] == {4: 2, 6: 1}
    assert summary["delta_vs_normal"] == 73
    assert summary["delta_vs_normal_plus_boss"] == 100 - (27 + 242)


@pytest.mark.skipif(not SAMPLE_R14_BOSS.is_file(), reason="Real R14 Boss sample frame not present")
def test_kill_audit_reads_real_r14_boss_bar_total():
    mod = _load_live_watch_module()
    collector = mod.KillAuditCollector()
    parser = FrameParser()
    bgr = cv2.imdecode(np.fromfile(str(SAMPLE_R14_BOSS), dtype=np.uint8), cv2.IMREAD_COLOR)
    obs = FrameObservation(phase=GamePhase.IDLE)

    # Confirm 2-frame lock reads Y == 73 from '42/73' on R14 Boss frame
    collector.observe(bgr, obs, current_round=14, parser=parser)
    collector.observe(bgr, obs, current_round=14, parser=parser)
    assert collector.boss_round_totals.get(14) == 73


def test_live_watch_default_interval():
    mod = _load_live_watch_module()
    parser = mod.build_arg_parser()
    default_args = parser.parse_args([])
    assert default_args.interval == pytest.approx(0.5)
    custom_args = parser.parse_args(["--interval", "0.3"])
    assert custom_args.interval == pytest.approx(0.3)
