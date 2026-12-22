"""Unit tests for the pywebview StatsApi JS bridge and snapshot security."""

import json
from pathlib import Path
from typing import Any

import pytest

from stronghold_stats.models import MatchRecord, RoundRecord
from stronghold_stats.storage import MatchDatabase
from stronghold_stats.ui import StatsApi
import stronghold_stats.ui.app as ui_app


def test_stats_api_list_detail_and_snapshot(tmp_path: Path):
    db = MatchDatabase(
        db_path=tmp_path / "stats.db",
        snapshots_dir=tmp_path / "snapshots",
    )
    db.ensure_demo_data()
    api = StatsApi(db)

    matches = api.list_matches()
    assert len(matches) == 2
    # Must be JSON-serializable for pywebview bridge
    json.dumps(matches, ensure_ascii=False)

    detail = api.get_match_detail("demo_coop_001")
    assert detail is not None
    assert detail["summary"]["total_covered"] > 0
    assert detail["summary"]["max_balance_discrepancy"] == 0
    json.dumps(detail, ensure_ascii=False)

    data_url = api.get_snapshot_data_url("demo_coop_001", 1)
    assert data_url is not None
    assert data_url.startswith("data:image/webp;base64,")
    assert len(data_url) > 500


def test_stats_api_rejects_snapshot_path_traversal(tmp_path: Path):
    secret_file = tmp_path / "secret.webp"
    secret_file.write_bytes(b"SECRET_BYTES")

    db = MatchDatabase(
        db_path=tmp_path / "stats.db",
        snapshots_dir=tmp_path / "snapshots",
    )
    db.init_db()
    db.save_match(
        MatchRecord(
            match_id="bad_path_match",
            started_at="2026-12-05 12:00:00",
            rounds=[
                RoundRecord(
                    round_num=1,
                    snapshot_path="../secret.webp",
                )
            ],
        )
    )
    api = StatsApi(db)
    assert api.get_snapshot_data_url("bad_path_match", 1) is None


def test_stats_api_career_overview_and_filters(tmp_path: Path):
    db = MatchDatabase(
        db_path=tmp_path / "stats.db",
        snapshots_dir=tmp_path / "snapshots",
    )
    db.init_db()

    db.save_career(
        {
            "season_id": "act3autochess",
            "updated_at": "2026-12-07 18:00:00",
            "player_name": "测试博士#1234",
            "player_level": 120,
            "avatar_url": "https://example.com/avatar.png",
            "max_mode": "规程等级18",
            "total_trophy": 900,
            "total_be_like": 55,
            "multi_total": 20,
            "multi_win": 15,
            "multi_hard_win": 12,
            "single_total": 5,
            "single_win": 4,
            "single_hard_win": 2,
            "top_bonds": ["精准", "灵巧", "奥术"],
            "top_strategies": [{"name": "二重奏", "initiator_name": "复奏", "count": 10}],
            "band_badges": [],
            "title_type_cnt": {"BOND": 10, "CHAR": 8, "COIN": 6, "DAMAGE": 7, "EQUIP": 9, "KILL": 5},
            "normal_titles": [{"id": "comment_11", "name": "一掷百金", "count": 12}],
            "special_titles": [{"id": "comment_4", "name": "救火队长", "count": 5}],
            "raw": {"huge_blob": "x" * 2048},
        }
    )

    db.save_match(
        MatchRecord(
            match_id="m_coop_win",
            started_at="2026-12-07 15:00:00",
            ended_at="2026-12-07 15:40:00",
            mode="coop",
            difficulty="终极模拟",
            strategy="正直教官",
            strategy_initiator="坚雷",
            duration_sec=2400,
            boss_name="“萨米的意志”",
            secret_boss_name="假想敌：管",
            skland_total_gold_spent=320,
            kill_count=280,
            result="win",
            final_round=15,
            primary_covenant="精准",
            skland_synced=True,
            final_covenants={"精准": 900, "灵巧": 600},
            active_non_stack_covenants=["绝技"],
            final_squad=[
                {"char_id": "char_001", "name": "阿米娅", "is_upgraded": True, "avatar_url": "a.png"},
                {"char_id": "char_002", "name": "鸿雪", "is_upgraded": False, "avatar_url": "b.png"},
            ],
            title_id="comment_11",
            rounds=[
                RoundRecord(round_num=1, starting_gold=4, shop_tier=1, snapshot_path="m_coop_win/r01.webp"),
            ],
        )
    )
    db.save_match(
        MatchRecord(
            match_id="m_coop_loss",
            started_at="2026-12-07 14:00:00",
            ended_at="2026-12-07 14:25:00",
            mode="coop",
            difficulty="终极模拟",
            strategy="二重奏",
            strategy_initiator="复奏",
            duration_sec=1500,
            boss_name="",
            secret_boss_name="",
            skland_total_gold_spent=180,
            kill_count=120,
            result="loss",
            final_round=10,
            primary_covenant="灵巧",
            skland_synced=True,
            final_covenants={"灵巧": 200},
            active_non_stack_covenants=["绝技", "调和"],
            final_squad=[
                {"char_id": "char_001", "name": "阿米娅", "is_upgraded": False, "avatar_url": "a.png"},
            ],
        )
    )
    db.save_match(
        MatchRecord(
            match_id="m_solo_win",
            started_at="2026-12-07 16:00:00",
            ended_at="2026-12-07 16:45:00",
            mode="solo",
            difficulty="规程等级17",
            strategy="正直教官",
            strategy_initiator="坚雷",
            duration_sec=2700,
            boss_name="假想敌：茧",
            secret_boss_name="假想敌：管",
            skland_total_gold_spent=310,
            kill_count=230,
            result="win",
            final_round=15,
            primary_covenant="精准",
            skland_synced=True,
            final_covenants={"精准": 680, "奥术": 200},
            active_non_stack_covenants=["绝技"],
            final_squad=[
                {"char_id": "char_001", "name": "阿米娅", "is_upgraded": True, "avatar_url": "a.png"},
            ],
            title_id="comment_4",
        )
    )

    api = StatsApi(db, auth_file=tmp_path / "no_auth.json")

    career = api.get_career()
    assert career is not None
    assert "raw" not in career
    assert career["player_name"] == "测试博士#1234"
    assert career["multi_win_rate"] == 0.75
    json.dumps(career, ensure_ascii=False)

    # list_matches new filters + flat keys
    all_real = api.list_matches(include_demo=False)
    assert len(all_real) == 3
    assert all_real[0]["match_id"] == "m_solo_win"
    assert all_real[0]["strategy_initiator"] == "坚雷"
    assert all_real[0]["boss_name"] == "假想敌：茧"
    assert all_real[0]["secret_boss_name"] == "假想敌：管"
    assert all_real[0]["kill_count"] == 230
    assert all_real[0]["skland_total_gold_spent"] == 310
    assert all_real[0]["has_local_rounds"] is False

    only_local = api.list_matches(include_demo=False, has_rounds_only=True)
    assert [m["match_id"] for m in only_local] == ["m_coop_win"]
    assert only_local[0]["has_local_rounds"] is True
    assert only_local[0]["has_snapshots"] is True

    by_diff = api.list_matches(include_demo=False, difficulty="规程等级17", result="win")
    assert [m["match_id"] for m in by_diff] == ["m_solo_win"]

    # Overview aggregation
    ov = api.get_overview_stats(include_demo=False)
    json.dumps(ov, ensure_ascii=False)
    assert ov["career"]["player_name"] == "测试博士#1234"
    assert ov["totals"]["total_matches"] == 3
    assert ov["totals"]["wins"] == 2
    assert ov["totals"]["losses"] == 1
    assert ov["totals"]["win_rate"] == round(2 / 3, 4)
    assert ov["totals"]["coop_matches"] == 2
    assert ov["totals"]["solo_matches"] == 1
    assert ov["totals"]["local_recorded_matches"] == 1
    assert ov["totals"]["boss_kill_matches"] == 2
    assert ov["totals"]["secret_boss_kills"] == 2
    assert ov["totals"]["max_primary_stack"] == {"covenant": "精准", "stack": 900, "match_id": "m_coop_win"}
    assert ov["by_strategy"][0]["strategy"] == "正直教官"
    assert ov["by_strategy"][0]["initiator"] == "坚雷"
    assert ov["by_strategy"][0]["total"] == 2
    assert ov["by_strategy"][0]["win_rate"] == 1.0
    assert ov["by_boss"][0]["boss_name"] == "假想敌：管"
    assert ov["by_boss"][0]["secret_kills"] == 2
    assert ov["top_operators"][0]["name"] == "阿米娅"
    assert ov["top_operators"][0]["picks"] == 3
    assert ov["top_operators"][0]["upgraded_picks"] == 2
    assert ov["top_operators"][0]["upgrade_rate"] == round(2 / 3, 4)
    assert len(ov["operator_winrates"]) == 1
    assert ov["operator_winrates"][0]["name"] == "阿米娅"
    assert ov["operator_winrates"][0]["win_rate"] == round(2 / 3, 4)
    assert len(ov["round_distribution"]) == 15
    assert ov["tier_timing"]["sample"] == {"wins": 1, "losses": 0}
    assert [t["match_id"] for t in ov["recent_trend"]] == ["m_coop_loss", "m_coop_win", "m_solo_win"]
    assert [t["title_id"] for t in ov["recent_trend"]] == ["", "comment_11", "comment_4"]
    assert [t["match_id"] for t in ov["covenant_trend"]] == ["m_coop_loss", "m_coop_win", "m_solo_win"]
    assert ov["covenant_trend"][0]["final_covenants"] == {"灵巧": 200}
    assert ov["covenant_trend"][1]["final_covenants"] == {"精准": 900, "灵巧": 600}
    assert ov["covenant_trend"][2]["final_covenants"] == {"精准": 680, "奥术": 200}
    assert ov["covenant_trend"][2]["strategy_initiator"] == "坚雷"

    # get_match_detail resolves title_name from career normal_titles / special_titles
    detail_normal = api.get_match_detail("m_coop_win")
    assert detail_normal is not None
    assert detail_normal["title_id"] == "comment_11"
    assert detail_normal["title_name"] == "一掷百金"
    assert detail_normal["damage_stats"] == []

    detail_special = api.get_match_detail("m_solo_win")
    assert detail_special is not None
    assert detail_special["title_id"] == "comment_4"
    assert detail_special["title_name"] == "救火队长"

    detail_empty = api.get_match_detail("m_coop_loss")
    assert detail_empty is not None
    assert detail_empty["title_id"] == ""
    assert detail_empty["title_name"] == ""

    # Filtered overview preserves full filter_options
    ov_solo = api.get_overview_stats(mode="solo", include_demo=False)
    assert ov_solo["totals"]["total_matches"] == 1
    assert "终极模拟" in ov_solo["filter_options"]["difficulties"]
    assert "规程等级17" in ov_solo["filter_options"]["difficulties"]


def test_stats_api_skland_status_and_sync_mocked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("SKLAND_CRED", raising=False)
    db = MatchDatabase(db_path=tmp_path / "stats.db", snapshots_dir=tmp_path / "snapshots")
    db.init_db()
    auth_file = tmp_path / "skland_auth.json"
    api = StatsApi(db, auth_file=auth_file, cache_file=tmp_path / "cache.json")

    status_empty = api.get_skland_status()
    assert status_empty["configured"] is False
    res_fail = api.sync_skland()
    assert res_fail["ok"] is False
    assert "凭据" in res_fail["error"]

    # Save synthetic auth and ensure cred is never leaked
    auth_file.write_text(
        json.dumps(
            {
                "cred": "SUPER_SECRET_CRED_VALUE",
                "uid": "100000001",
                "nick_name": "测试博士#1",
                "channel_name": "官服",
            }
        ),
        encoding="utf-8",
    )
    status_ok = api.get_skland_status()
    assert status_ok["configured"] is True
    assert status_ok["uid"] == "100000001"
    assert "SUPER_SECRET_CRED_VALUE" not in json.dumps(status_ok, ensure_ascii=False)

    class _StubSklandClient:
        def __init__(self, cred: str, **_kwargs: Any) -> None:
            self.cred = cred

        def get_arknights_binding(self) -> dict[str, Any]:
            return {"uid": "100000001", "nick_name": "测试博士#1", "channel_name": "官服", "channel_master_id": "1"}

        def get_garrison_resource(self, season_id: str = "") -> dict[str, Any]:
            return {
                "versionInfo": {"seasonId": "act3autochess", "versionId": "v1"},
                "strategies": [{"strategyId": "band_limit", "name": "正直教官", "initiatorName": "坚雷"}],
                "bonds": [{"bondId": "b_acc", "name": "精准"}],
                "chars": [],
                "items": [],
            }

        def get_garrison_history(self, season_id: str = "") -> dict[str, Any]:
            return {
                "records": [
                    {
                        "id": "rec_mock_1",
                        "activityId": "act3autochess",
                        "gameStartTs": 1796630000,
                        "gameEndTs": 1796632000,
                        "modeType": "SINGLE",
                        "mode": "规程等级18",
                        "bandId": "band_limit",
                        "completeState": 1,
                        "passRound": 15,
                        "coinCost": 300,
                        "killCnt": 240,
                        "acBossInfo": [{"bossId": "boss_6", "isHidden": False, "isKilled": True}],
                        "bondInfo": [{"bondId": "b_acc", "layer": 500, "activate": 1}],
                        "chessSquad": [],
                    }
                ]
            }

        def get_garrison_career(self, season_id: str = "") -> dict[str, Any]:
            return {
                "gameUserInfo": {"name": "测试博士#1", "level": 90, "avatar": {"url": ""}},
                "career": {
                    "mode": "规程等级18",
                    "totalMultiBattleCnt": 10,
                    "totalMultiBattleWinCnt": 8,
                    "totalSingleBattleCnt": 4,
                    "totalSingleBattleWinCnt": 3,
                    "titleTypeCnt": {"BOND": 5},
                },
            }

    monkeypatch.setattr(ui_app, "SklandClient", _StubSklandClient)
    sync_res = api.sync_skland()
    json.dumps(sync_res, ensure_ascii=False)
    assert sync_res["ok"] is True
    assert sync_res["total_records"] == 1
    assert sync_res["career_updated"] is True
    assert sync_res["career"]["max_mode"] == "规程等级18"
    assert len(api.list_matches(include_demo=False)) == 1


REAL_DB = Path(__file__).resolve().parents[1] / "data" / "stronghold_stats.db"
REAL_SNAPS = Path(__file__).resolve().parents[1] / "data" / "snapshots"


@pytest.mark.skipif(not REAL_DB.is_file(), reason="Real SQLite database not present")
def test_stats_api_real_db_smoke():
    db = MatchDatabase(db_path=REAL_DB, snapshots_dir=REAL_SNAPS)
    api = StatsApi(db)

    career = api.get_career()
    assert career is not None
    assert "raw" not in career
    assert career["player_name"]
    json.dumps(career, ensure_ascii=False)

    matches = api.list_matches(include_demo=False)
    assert len(matches) >= 100
    json.dumps(matches, ensure_ascii=False)

    ov = api.get_overview_stats(include_demo=False)
    json.dumps(ov, ensure_ascii=False)
    assert ov["totals"]["total_matches"] >= 100
    assert len(ov["by_strategy"]) > 0
    assert len(ov["by_boss"]) > 0
    assert len(ov["top_operators"]) > 0
    assert len(ov["operator_winrates"]) > 0
    assert len(ov["round_distribution"]) > 0
    assert "tier_timing" in ov
    assert "boss_kill_matches" in ov["totals"]
    assert len(ov["recent_trend"]) > 0
    assert "title_id" in ov["recent_trend"][0]
    assert len(ov["covenant_trend"]) > 0


def test_stats_api_settings_and_credentials(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("SKLAND_CRED", raising=False)
    db = MatchDatabase(
        db_path=tmp_path / "stats.db",
        snapshots_dir=tmp_path / "snapshots",
    )
    db.init_db()
    auth_file = tmp_path / "skland_auth.json"
    settings_file = tmp_path / "app_settings.json"
    api = StatsApi(db, auth_file=auth_file, settings_file=settings_file)

    # Defaults
    defaults = api.get_settings()
    assert defaults["enable_hover_tooltip"] is True
    assert defaults["auto_popup_after_match"] is True
    assert defaults["skland_auto_sync_after_match"] is True
    assert defaults["skland_sync_wait_sec"] == 8
    assert defaults["skland_auto_sync_on_launch"] is False
    assert defaults["capture_mode"] == ""
    assert defaults["onboarding_done"] is False

    # Partial update + clamping + persistence
    updated = api.update_settings(
        {
            "enable_hover_tooltip": False,
            "auto_popup_after_match": False,
            "skland_sync_wait_sec": 999,
            "skland_auto_sync_on_launch": True,
        }
    )
    assert updated["enable_hover_tooltip"] is False
    assert updated["auto_popup_after_match"] is False
    assert updated["skland_sync_wait_sec"] == 60
    assert updated["skland_auto_sync_on_launch"] is True
    assert settings_file.is_file()
    assert api.get_settings() == updated

    # First-run guide: capture mode is validated, onboarding flag persists
    guided = api.update_settings({"capture_mode": "Screenshot", "onboarding_done": True})
    assert guided["capture_mode"] == "screenshot"
    assert guided["onboarding_done"] is True
    assert api.update_settings({"capture_mode": "bogus"})["capture_mode"] == ""
    assert api.get_settings()["close_behavior"] == "ask"
    api.close_choice("tray", remember=True)
    assert api.get_settings()["close_behavior"] == "tray"
    api.close_choice("exit", remember=False)
    assert api.get_settings()["close_behavior"] == "tray"

    # Save & clear Skland credentials via stub client
    class _BindingClient:
        def __init__(self, cred: str, **_kwargs: Any) -> None:
            self.cred = cred

        def get_arknights_binding(self) -> dict[str, Any]:
            role = {
                "uid": "100000001",
                "nick_name": "设置博士#999",
                "channel_name": "官服",
                "channel_master_id": "1",
            }
            return {**role, "roles": [role]}

    monkeypatch.setattr(ui_app, "SklandClient", _BindingClient)
    save_res = api.save_skland_credentials("abcdefgh12345678")
    assert save_res["ok"] is True
    assert save_res["status"]["configured"] is True
    assert save_res["status"]["source"] == "file"
    assert save_res["status"]["has_file_cred"] is True
    assert save_res["status"]["cred_masked"] == "abcd••••5678"
    assert save_res["status"]["nick_name"] == "设置博士#999"
    assert auth_file.is_file()

    clear_res = api.clear_skland_credentials()
    assert clear_res["ok"] is True
    assert clear_res["status"]["configured"] is False
    assert clear_res["status"]["has_file_cred"] is False
    assert not auth_file.is_file()


def test_network_capture_setting_defaults_off_and_reports_status(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    db = MatchDatabase(db_path=tmp_path / "stats.db", snapshots_dir=tmp_path / "snapshots")
    db.init_db()
    api = StatsApi(db, settings_file=tmp_path / "app_settings.json")
    monkeypatch.setattr(
        ui_app,
        "capture_status",
        lambda: {"npcap_installed": True, "ready": True, "error": "", "game_running": False},
    )

    assert api.get_settings()["network_capture_enabled"] is False
    assert api.get_network_capture_status()["enabled"] is False

    assert api.update_settings({"network_capture_enabled": "on"})["network_capture_enabled"] is True
    status = api.get_network_capture_status()
    assert status["enabled"] is True and status["ready"] is True
    json.dumps(status)

def test_network_import_offline_and_preserve_after_sync(tmp_path, monkeypatch):
    from stronghold_stats.net import review
    from stronghold_stats.net.match import MatchSummary

    db = MatchDatabase(tmp_path / "stats.db", tmp_path / "snapshots")
    db.init_db()
    api = StatsApi(db)
    with pytest.raises(ValueError):
        api.network_action("start")  # live recording is automatic now
    with pytest.raises(ValueError):
        api.network_action("import", "../test.pcap")
    folder = tmp_path / "captures"
    folder.mkdir()
    (folder / "test.pcap").touch()
    battle = MatchSummary(mode_id="mode_single_10", self_uid=1, settled=True,
                          defeated_boss_rounds=[14], started_at=100, ended_at=1000)
    battle.round(1).seat(1).leaked = 0
    battle.round(14).seat(1).hp_after = 6
    monkeypatch.setattr(review, "battles", lambda path: [battle])
    mid, = api.network_action("import", "test.pcap")["ids"]
    assert api.network_action("import", "test.pcap")["ids"] == [mid]
    assert len(api.list_matches(has_rounds_only=True)) == 1
    match = db.get_match(mid)
    assert match.result == "win"
    match.skland_synced = True
    db.save_match(match)
    rows = api.get_match_detail(mid)["network"]["rows"]
    assert rows[0]["leaked"] == 0 and rows[0]["rescued"] is None
    assert rows[1]["boss"] and rows[1]["leaked"] is None
    assert api.delete_match(mid)
    assert db.network_report(mid) is None


def test_untrustworthy_capture_is_not_written(tmp_path, monkeypatch):
    from collections import Counter
    from stronghold_stats.net import review
    from stronghold_stats.net.match import MatchSummary

    db = MatchDatabase(tmp_path / "stats.db", tmp_path / "snapshots")
    db.init_db()
    good = MatchSummary(mode_id="mode_single_10", self_uid=1, settled=True,
                        started_at=100, ended_at=1000, frames_ok=500)
    good.round(1).seat(1).leaked = 0
    bad = MatchSummary(mode_id="mode_single_10", self_uid=1, started_at=2000, ended_at=3000,
                       frames_ok=400, decode_errors=Counter({("down", 302): 40}))
    bad.round(1).seat(1)
    lost = MatchSummary(mode_id="mode_single_10", self_uid=None, started_at=4000, ended_at=5000,
                        frames_ok=600)
    assert review.battle_problem(good) == ""
    assert "解析出错" in review.battle_problem(bad)
    assert "座位" in review.battle_problem(lost)

    monkeypatch.setattr(review, "battles", lambda path: [good, bad, lost])
    problems = []
    ids = review.import_capture(db, tmp_path / "x.pcap", problems)
    assert len(ids) == 1 and len(problems) == 2
    assert len(db.list_matches(include_demo=False)) == 1


def test_rejoined_match_is_saved_once(tmp_path, monkeypatch):
    import struct
    from stronghold_stats.net import review
    from stronghold_stats.net.framing import Frame
    from stronghold_stats.net.match import summarize_connections

    def text(value):
        return struct.pack("!H", len(value)) + value.encode()

    def scene(state, number):
        return struct.pack("!bBBq", 0, state, number, 0) + bytes(22)

    def connection(start, seed, first_round, last_round):
        player = text("account") + b"\x01" + bytes(4) + text("me") + bytes(10 + 5 + 2 + 1 + 2 + 2)
        opening = (text("mode_multi_abyss") + text("act3autochess_m11") + bytes(4)
                   + struct.pack("!iBHH", seed, 1, 0, 1) + player + scene(3, first_round) + bytes(2))
        frames = [Frame("down", 300, opening, start)]
        for n in range(first_round, last_round + 1):
            finish = struct.pack("!BBHH", n, 0, 0, 0)
            frames += [Frame("down", 302, scene(5, n), start + n), Frame("up", 311, finish, start + n + 0.5)]
        return frames

    first, rejoin = connection(1000.0, 7, 1, 10), connection(2000.0, 7, 10, 15)
    other = connection(5000.0, 8, 1, 3)
    unknown = [connection(t, 0, 1, 2) for t in (8000.0, 9000.0)]  # no seed: cannot tell, keep apart
    matches = summarize_connections([rejoin, other, first, *unknown])
    assert [(m.started_at, sorted(m.rounds), m.rejoined_at) for m in matches[:2]] == [
        (1000.0, list(range(1, 16)), [2000.0]), (5000.0, [1, 2, 3], []),
    ]
    assert len(matches) == 4

    # Importing again replaces the halves an earlier version saved separately.
    db = MatchDatabase(tmp_path / "stats.db", tmp_path / "snapshots")
    db.init_db()
    for flows, count in (([first], 1), ([rejoin], 2), ([first, rejoin], 1)):
        monkeypatch.setattr(review, "battles", lambda path: summarize_connections(flows))
        ids = review.import_capture(db, tmp_path / "x.pcap")
        assert len(db.list_matches(include_demo=False)) == count
    assert [r["number"] for r in db.network_report(ids[0])["rows"]] == list(range(1, 16))
