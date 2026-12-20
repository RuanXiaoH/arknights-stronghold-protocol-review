"""Offline unit tests for Skland API signing, client retry/decoding, mapping, career, and DB merge."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from stronghold_stats.models import MatchRecord, RoundRecord
from stronghold_stats.skland import (
    BOSS_NAME_MAP,
    GarrisonResourceCatalog,
    SklandClient,
    generate_sign,
    merge_skland_into_local_match,
    parse_skland_career,
    parse_skland_record,
    sync_records_to_db,
)
from stronghold_stats.storage import MatchDatabase
from stronghold_stats.skland.client import SklandAuthError, SklandRoleNotFoundError

DUMP_PATH = Path(__file__).resolve().parents[1] / "data" / "skland_dump.json"


def _sample_resource_payload(*, as_dict: bool = False) -> dict[str, Any]:
    chars = [
        {
            "charId": "char_1035_wisdel",
            "name": "维什戴尔",
            "avatarUrl": "https://example.com/wisdel.png",
            "charProfession": "SNIPER",
            "charSubProfession": "bombarder",
            "shopLevel": 5,
            "skills": [{"skillId": "skchr_wisdel_3", "name": "爆裂黎明"}],
            "modules": [{"moduleId": "uniequip_002_wisdel", "name": "祖宗发射器"}],
        },
        {
            "charId": "char_4087_ines",
            "name": "伊内丝",
            "avatarUrl": "https://example.com/ines.png",
            "charProfession": "PIONEER",
            "charSubProfession": "agent",
            "shopLevel": 4,
            "skills": [{"skillId": "skchr_ines_2", "name": "暗夜无明"}],
            "modules": [],
        },
    ]
    items = [
        {"itemId": "item_01", "name": "精准瞄具", "effectDesc": "攻击力提升", "iconUrl": "https://example.com/i1.png"},
        {"itemId": "item_02", "name": "灵巧护符", "effectDesc": "攻速提升", "iconUrl": "https://example.com/i2.png"},
    ]
    strategies = [
        {"strategyId": "band_limit", "name": "正直教官", "initiatorName": "坚雷"},
        {"strategyId": "band_bonus", "name": "二重奏", "initiatorName": "复奏"},
    ]
    bonds = [
        {"bondId": "preciShip", "name": "精准", "bondType": 2},
        {"bondId": "skillfulShip", "name": "灵巧", "bondType": 2},
        {"bondId": "visiShip", "name": "远见", "bondType": 2},
        {"bondId": "suntShip", "name": "绝技", "bondType": 2},
        {"bondId": "maniShip", "name": "调和", "bondType": 2},
    ]
    if as_dict:
        return {
            "versionInfo": {"seasonId": "act3autochess", "versionId": "v3_1"},
            "seasons": [{"seasonId": "act3autochess", "name": "卫戍协议：规程"}],
            "chars": {c["charId"]: c for c in chars},
            "items": {i["itemId"]: i for i in items},
            "strategies": {s["strategyId"]: s for s in strategies},
            "bonds": {b["bondId"]: b for b in bonds},
        }
    return {
        "versionInfo": {"seasonId": "act3autochess", "versionId": "v3_1"},
        "seasons": [{"seasonId": "act3autochess", "name": "卫戍协议：规程"}],
        "chars": chars,
        "items": items,
        "strategies": strategies,
        "bonds": bonds,
    }


def test_generate_sign_matches_hmac_md5_spec():
    token = "test_sign_token_123"
    path = "/api/v1/game/garrison/guide/history-log"
    query = "seasonId=act3autochess"
    ts = 1765000000

    actual = generate_sign(token, path, query, ts, platform="1", device_id="", v_name="1.21.0")

    header_json = '{"platform":"1","timestamp":"1765000000","dId":"","vName":"1.21.0"}'
    raw = f"{path}{query}{ts}{header_json}"
    expected_hmac = hmac.new(token.encode("utf-8"), raw.encode("utf-8"), hashlib.sha256).hexdigest()
    expected = hashlib.md5(expected_hmac.encode("utf-8")).hexdigest()

    assert actual == expected
    assert len(actual) == 32


def test_skland_client_refresh_retry_binding_and_career_base64():
    calls: list[tuple[str, str, dict[str, str]]] = []
    history_attempts = {"count": 0}
    career_inner = {
        "career": {
            "bandBadges": [{"id": "band_limit", "masterVictor": True}],
            "titleTypeCnt": {"COIN": 5, "KILL": 12},
        }
    }
    career_b64 = base64.b64encode(json.dumps(career_inner).encode("utf-8")).decode("ascii")

    def fake_transport(
        method: str,
        url: str,
        headers: dict[str, str],
        _body: bytes | None,
        _timeout: float,
    ) -> tuple[int, bytes]:
        calls.append((method, url, dict(headers)))
        if "/api/v1/auth/refresh" in url:
            assert "token" not in headers
            assert headers["cred"] == "mock_cred_abc"
            ts = int(headers["timestamp"])
            expected_sign = generate_sign("", "/api/v1/auth/refresh", "", ts)
            assert headers["sign"] == expected_sign
            tok = f"tok_{len(calls)}"
            return 200, json.dumps({"code": 0, "data": {"token": tok, "expiresIn": 600}}).encode("utf-8")

        if "/api/v1/game/player/binding" in url:
            assert headers.get("token", "").startswith("tok_")
            return 200, json.dumps(
                {
                    "code": 0,
                    "data": {
                        "list": [
                            {
                                "appCode": "arknights",
                                "defaultUid": "12345678",
                                "bindingList": [
                                    {
                                        "uid": "12345678",
                                        "nickName": "软小猪",
                                        "channelName": "官服",
                                        "channelMasterId": "1",
                                    }
                                ],
                            }
                        ]
                    },
                }
            ).encode("utf-8")

        if "/api/v1/game/garrison/guide/history-log" in url:
            assert headers.get("sk-game-role") == "1_12345678_0"
            history_attempts["count"] += 1
            if history_attempts["count"] == 1:
                return 403, json.dumps({"code": 10002, "message": "token expired"}).encode("utf-8")
            return 200, json.dumps({"code": 0, "data": {"records": [{"id": "rec_99"}]}}).encode("utf-8")

        if "/api/ms/game/arknights/garrison/info" in url:
            assert headers.get("x-transformed") == "base64"
            assert "sk-game-role" not in headers
            return 200, json.dumps({"code": 0, "data": {"content": career_b64}}).encode("utf-8")

        raise AssertionError(f"Unexpected URL: {url}")

    client = SklandClient("mock_cred_abc", transport=fake_transport)
    binding = client.get_arknights_binding()
    assert binding["uid"] == "12345678"
    assert binding["nick_name"] == "软小猪"

    hist = client.get_garrison_history(season_id="act3autochess")
    assert history_attempts["count"] == 2
    assert hist["records"] == [{"id": "rec_99"}]

    career = client.get_garrison_career(season_id="act3autochess")
    assert career["career"]["titleTypeCnt"]["COIN"] == 5


@pytest.mark.parametrize("message,expected", [
    ("未查询到游戏角色", SklandRoleNotFoundError),
    ("未登录", SklandAuthError),
])
def test_history_retry_uses_same_uid_only_for_role_not_found(message, expected):
    calls = []

    def fake_transport(_method, url, _headers, _body, _timeout):
        calls.append(url)
        if "/garrison/guide/history-log" in url:
            return 403, json.dumps({"code": 10001, "message": message}).encode()
        assert "/garrison/info?uid=2002&activityId=act3autochess" in url
        return 403, json.dumps({"code": 10001, "message": message}).encode()

    client = SklandClient("test-cred", token="test-token", uid="2002", channel_master_id="2",
                          transport=fake_transport)
    with pytest.raises(expected):
        client.get_garrison_history(season_id="act3autochess")
    assert len(calls) == (2 if expected is SklandRoleNotFoundError else 1)


def test_parse_skland_record_boss_map_non_stack_and_binary_upgrade():
    cat_list = GarrisonResourceCatalog.from_api_data(_sample_resource_payload(as_dict=False))
    cat_dict = GarrisonResourceCatalog.from_api_data(_sample_resource_payload(as_dict=True))
    assert cat_list.default_season_id == "act3autochess"
    assert cat_dict.chars_by_id["char_1035_wisdel"]["name"] == "维什戴尔"
    assert BOSS_NAME_MAP["boss_12"] == "假想敌：茧"
    assert BOSS_NAME_MAP["boss_17"] == "矩兽"

    start_ts = int(datetime(2026, 12, 6, 12, 50, 0).timestamp())
    end_ts_ms = int(datetime(2026, 12, 6, 13, 36, 0).timestamp() * 1000)
    raw_rec = {
        "id": "match_9001",
        "activityId": "act3autochess",
        "mode": "终极模拟",
        "modeType": "MULTI",
        "modeDifficulty": "ABYSS",
        "completeState": 1,
        "teamComplete": 1,
        "passRound": 15,
        "gameStartTs": start_ts,
        "gameEndTs": end_ts_ms,
        "coinCost": 229,
        "killCnt": 325,
        "bandId": "band_limit",
        "title": "comment_11",
        "acBossInfo": [
            {"bossId": "boss_12", "isHidden": False, "isKilled": True},
            {"bossId": "boss_15", "isHidden": True, "isKilled": True},
        ],
        "bondInfo": [
            {"bondId": "preciShip", "activate": 1, "layer": 462},
            {"bondId": "skillfulShip", "activate": 1, "layer": 247},
            {"bondId": "visiShip", "activate": 1, "layer": 193},
            {"bondId": "suntShip", "activate": 1, "layer": 0},
            {"bondId": "maniShip", "activate": 1, "layer": 0},
            # An active stacking covenant with 0 layers is not a non-stacking covenant.
            {"bondId": "victoriaShip", "activate": 1, "layer": 0},
        ],
        "chessSquad": [
            {
                "charId": "char_1035_wisdel",
                "skillId": "skchr_wisdel_3",
                "moduleId": "uniequip_002_wisdel",
                "mergeLevel": 1,
                "chessInfo": {"chessLevel": 5, "charProfession": "SNIPER"},
                "equips": [{"itemId": "item_01"}, "item_02"],
            },
            {
                "charId": "char_4087_ines",
                "skillId": "skchr_ines_2",
                "mergeLevel": 0,
                "chessInfo": {"chessLevel": 4, "charProfession": "PIONEER"},
                "equips": [{"equipId": "item_02"}],
            },
        ],
    }

    match = parse_skland_record(raw_rec, cat_dict)
    assert match.match_id == "skland_match_9001"
    assert match.started_at == "2026-12-06 12:50:00"
    assert match.ended_at == "2026-12-06 13:36:00"
    assert match.duration_sec == 46 * 60
    assert match.mode == "coop"
    assert match.difficulty == "终极模拟"
    assert match.strategy == "正直教官"
    assert match.strategy_initiator == "坚雷"
    assert match.result == "win"
    assert match.final_round == 15
    assert match.skland_total_gold_spent == 229
    assert match.kill_count == 325
    assert match.boss_name == "假想敌：茧"
    assert match.secret_boss_name == "假想敌：茧"
    assert match.title_id == "comment_11"
    assert match.damage_stats == []
    assert match.to_dict()["title_id"] == "comment_11"
    assert match.to_dict()["damage_stats"] == []
    assert match.primary_covenant == "精准"
    assert match.final_covenants == {"精准": 462, "灵巧": 247, "远见": 193}
    assert match.active_non_stack_covenants == ["绝技", "调和"]
    assert len(match.final_squad) == 2
    assert match.final_squad[0]["is_upgraded"] is True
    assert match.final_squad[1]["is_upgraded"] is False
    assert match.final_squad[0]["skill_name"] == "爆裂黎明"
    assert match.final_squad[0]["module_name"] == "祖宗发射器"
    assert [e["name"] for e in match.final_squad[0]["equips"]] == ["精准瞄具", "灵巧护符"]


def test_merge_sync_and_career_db_roundtrip(tmp_path: Path):
    db = MatchDatabase(db_path=tmp_path / "stats.db", snapshots_dir=tmp_path / "snaps")
    db.init_db()

    # Local vision match recorded initiator name '坚雷' during 2/3 opening
    local_match = MatchRecord(
        match_id="local_20261206_124827",
        started_at="2026-12-06 12:48:27",
        ended_at="2026-12-06 13:36:39",
        mode="coop",
        difficulty="终极模拟",
        strategy="坚雷",
        opening_covenants=["精准", "灵巧", "远见"],
        banned_core_covenants=["炎", "叙拉古", "卡西米尔", "乌萨斯", "莱塔尼亚"],
        banned_extra_covenants=["迅捷", "坚守", "助力", "奇迹", "不屈"],
        boss_name="假想敌：茧",
        result="win",
        final_round=15,
        primary_covenant="精准",
        final_covenants={"精准": 380, "灵巧": 247},
        rounds=[
            RoundRecord(round_num=1, shop_tier=1, starting_gold=4, leaked_count=0, snapshot_path="local/r01.webp"),
            RoundRecord(round_num=6, shop_tier=4, upgraded_to_tier=4, starting_gold=9, leaked_count=9, snapshot_path="local/r06.webp"),
        ],
    )
    db.save_match(local_match)

    catalog = GarrisonResourceCatalog.from_api_data(_sample_resource_payload())
    matched_rec = {
        "id": "sk_1001",
        "activityId": "act3autochess",
        "mode": "终极模拟",
        "modeType": "MULTI",
        "modeDifficulty": "ABYSS",
        "completeState": 1,
        "teamComplete": 1,
        "passRound": 15,
        "gameStartTs": int(datetime(2026, 12, 6, 12, 50, 4).timestamp()),
        "gameEndTs": int(datetime(2026, 12, 6, 13, 36, 30).timestamp()),
        "coinCost": 229,
        "killCnt": 325,
        "bandId": "band_limit",
        "title": "comment_4",
        "acBossInfo": [
            {"bossId": "boss_12", "isHidden": False, "isKilled": True},
            {"bossId": "boss_15", "isHidden": True, "isKilled": True},
        ],
        "bondInfo": [
            {"bondId": "preciShip", "activate": 1, "layer": 462},
            {"bondId": "skillfulShip", "activate": 1, "layer": 247},
            {"bondId": "visiShip", "activate": 1, "layer": 193},
            {"bondId": "suntShip", "activate": 1, "layer": 0},
        ],
        "chessSquad": [
            {
                "charId": "char_1035_wisdel",
                "skillId": "skchr_wisdel_3",
                "moduleId": "uniequip_002_wisdel",
                "mergeLevel": 1,
                "chessInfo": {"chessLevel": 5},
                "equips": [{"itemId": "item_01"}],
            }
        ],
    }
    standalone_rec = {
        "id": "sk_1002",
        "activityId": "act3autochess",
        "mode": "规程等级16",
        "modeType": "SINGLE",
        "modeDifficulty": "ABYSS",
        "completeState": 0,
        "teamComplete": 1,  # personal completeState=0 -> must count as loss!
        "passRound": 12,
        "gameStartTs": int(datetime(2026, 12, 7, 10, 0, 0).timestamp()),
        "gameEndTs": int(datetime(2026, 12, 7, 10, 28, 0).timestamp()),
        "coinCost": 210,
        "killCnt": 190,
        "bandId": "band_bonus",
        "title": "comment_11",
        "acBossInfo": [{"bossId": "boss_7", "isHidden": False, "isKilled": True}],
        "bondInfo": [{"bondId": "skillfulShip", "activate": 1, "layer": 180}],
        "chessSquad": [],
    }

    sync_res = sync_records_to_db([matched_rec, standalone_rec], catalog, db, season_id="act3autochess")
    assert sync_res["total_records"] == 2
    assert sync_res["merged_local"] == 1
    assert sync_res["standalone_saved"] == 1

    reloaded_local = db.get_match("local_20261206_124827")
    assert reloaded_local is not None
    assert reloaded_local.skland_synced is True
    assert reloaded_local.strategy == "正直教官"
    assert reloaded_local.strategy_initiator == "坚雷"
    assert reloaded_local.skland_total_gold_spent == 229
    assert reloaded_local.kill_count == 325
    assert reloaded_local.duration_sec > 2000
    assert reloaded_local.boss_name == "假想敌：茧"
    assert reloaded_local.secret_boss_name == "假想敌：茧"
    assert reloaded_local.title_id == "comment_4"
    assert reloaded_local.damage_stats == []
    assert reloaded_local.final_covenants == {"精准": 462, "灵巧": 247, "远见": 193}
    assert reloaded_local.active_non_stack_covenants == ["绝技"]
    assert len(reloaded_local.final_squad) == 1
    assert reloaded_local.final_squad[0]["is_upgraded"] is True
    assert len(reloaded_local.banned_core_covenants) == 5
    assert len(reloaded_local.rounds) == 2
    assert reloaded_local.rounds[1].leaked_count == 9
    assert reloaded_local.rounds[1].snapshot_path == "local/r06.webp"

    reloaded_standalone = db.get_match("skland_sk_1002")
    assert reloaded_standalone is not None
    assert reloaded_standalone.mode == "solo"
    assert reloaded_standalone.difficulty == "规程等级16"
    assert reloaded_standalone.strategy == "二重奏"
    assert reloaded_standalone.strategy_initiator == "复奏"
    assert reloaded_standalone.result == "loss"
    assert reloaded_standalone.boss_name == "“萨米的意志”"
    assert reloaded_standalone.kill_count == 190
    assert reloaded_standalone.title_id == "comment_11"

    # Career parse + DB round-trip
    career_payload = {
        "gameUserInfo": {
            "name": "软小猪#4570",
            "level": 86,
            "avatar": {"url": "https://example.com/avatar.png"},
        },
        "career": {
            "mode": "规程等级16",
            "totalTrophyCnt": 840,
            "totalBeLikeCnt": 184,
            "totalMultiBattleCnt": 176,
            "totalMultiBattleWinCnt": 99,
            "totalMultiBattleHardWinCnt": 92,
            "totalSingleBattleCnt": 10,
            "totalSingleBattleWinCnt": 8,
            "totalSingleBattleHardWinCnt": 0,
            "top1ActivateBondId": "preciShip",
            "top2ActivateBondId": "visiShip",
            "top1BandUseId": "band_bonus",
            "top1BandUseCnt": 84,
            "bandBadges": [{"id": "band_bonus", "masterVictor": True}],
            "titleTypeCnt": {"BOND": 140, "CHAR": 136, "COIN": 108, "DAMAGE": 79, "EQUIP": 130, "KILL": 38},
            "normalTitles": [{"name": "不朽盟约", "count": 132}],
            "specialTitles": [{"name": "救火队长", "count": 36}],
        },
    }
    parsed_career = parse_skland_career(career_payload, catalog, season_id="act3autochess")
    db.save_career(parsed_career)
    loaded_career = db.get_career()
    assert loaded_career is not None
    assert loaded_career["player_name"] == "软小猪#4570"
    assert loaded_career["multi_total"] == 176
    assert loaded_career["multi_win"] == 99
    assert loaded_career["top_bonds"] == ["精准", "远见"]
    assert loaded_career["top_strategies"][0]["name"] == "二重奏"
    assert loaded_career["title_type_cnt"]["BOND"] == 140

    # Direct merge helper sanity check
    direct = merge_skland_into_local_match(local_match, parse_skland_record(matched_rec, catalog))
    assert direct.match_id == local_match.match_id
    assert direct.skland_synced is True

    # Mode-tolerant merge: local defaulted to 'coop', Skland SINGLE overrides to 'solo'
    local_solo_default_coop = MatchRecord(
        match_id="local_solo_default_coop",
        started_at="2026-12-07 16:31:48",
        ended_at="2026-12-07 17:16:26",
        mode="coop",
        difficulty="常规模拟",
        rounds=[RoundRecord(round_num=1, shop_tier=1, starting_gold=4)],
    )
    db.save_match(local_solo_default_coop)
    sk_solo = {
        "id": "sk_solo_99",
        "activityId": "act3autochess",
        "mode": "规程等级17",
        "modeType": "SINGLE",
        "modeDifficulty": "ABYSS",
        "completeState": 1,
        "passRound": 15,
        "gameStartTs": int(datetime(2026, 12, 7, 16, 32, 55).timestamp()),
        "gameEndTs": int(datetime(2026, 12, 7, 17, 16, 34).timestamp()),
        "coinCost": 311,
        "killCnt": 233,
        "bandId": "band_limit",
        "acBossInfo": [{"bossId": "boss_12", "isHidden": False, "isKilled": True}],
        "bondInfo": [{"bondId": "preciShip", "activate": 1, "layer": 689}],
        "chessSquad": [],
    }
    res2 = sync_records_to_db([sk_solo], catalog, db, season_id="act3autochess")
    assert res2["merged_local"] == 1
    merged_solo = db.get_match("local_solo_default_coop")
    assert merged_solo is not None
    assert merged_solo.mode == "solo"
    assert merged_solo.difficulty == "规程等级17"
    assert merged_solo.kill_count == 233


@pytest.mark.skipif(not DUMP_PATH.is_file(), reason="Real Skland dump not present")
def test_real_skland_dump_parses_cleanly():
    bundle = json.loads(DUMP_PATH.read_text(encoding="utf-8"))
    catalog = GarrisonResourceCatalog.from_api_data(bundle["resource"])
    records = bundle["history"]["records"]
    assert len(records) > 0

    parsed = [parse_skland_record(r, catalog) for r in records]
    # Verify every boss name resolved cleanly (zero unmapped boss_ fallback labels)
    for m in parsed:
        assert "boss_" not in m.boss_name
        assert "boss_" not in m.secret_boss_name

    # Spot check 2026-12-06 12:50 match matching our local capture session
    target = next(
        (m for m in parsed if m.match_id == "skland_100000001-act3autochess-1796532604"),
        None,
    )
    if target is not None:
        assert target.strategy == "正直教官"
        assert target.strategy_initiator == "坚雷"
        assert target.skland_total_gold_spent == 229
        assert target.kill_count == 325
        assert target.boss_name == "假想敌：茧"
        assert target.secret_boss_name == "假想敌：茧"
        assert "绝技" in target.active_non_stack_covenants

    career = parse_skland_career(bundle["career"], catalog, season_id=bundle.get("season_id", ""))
    assert career["multi_total"] > 0
    assert len(career["title_type_cnt"]) == 6


def test_apply_elite_equips_takes_elite_ids_from_career_records():
    from stronghold_stats.skland import apply_elite_equips

    def unit(chess, *equips):
        return {"chessId": chess, "equips": [{"equipId": e} for e in equips]}

    records = [{"id": "r1", "chessSquad": [unit("c1", "chess_item_3_07_e_a", "chess_item_6_03_e_a"), unit("c2")]},
               {"id": "r2", "chessSquad": [unit("c9", "chess_item_1_01_e_a")]}]
    career = {"history": {"records": [
        {"id": "r1", "chessSquad": [unit("c1", "chess_item_3_07_e_b", "chess_item_6_03_e_a"), unit("c2")]},
        {"id": "r2", "chessSquad": [unit("cX", "chess_item_1_01_e_b")]},  # different unit: untouched
    ]}}
    assert apply_elite_equips(records, career) == 1
    assert records[0]["chessSquad"][0]["equips"][0]["equipId"] == "chess_item_3_07_e_b"
    assert records[1]["chessSquad"][0]["equips"][0]["equipId"] == "chess_item_1_01_e_a"
    assert apply_elite_equips(records, {}) == 0


def test_elite_equip_maps_to_base_item_and_is_flagged():
    if not DUMP_PATH.exists():
        pytest.skip("local Skland dump unavailable")
    from stronghold_stats.skland import apply_elite_equips

    dump = json.loads(DUMP_PATH.read_text(encoding="utf-8"))
    catalog = GarrisonResourceCatalog.from_api_data(dump["resource"])
    records = dump["history"]["records"]
    assert apply_elite_equips(records, dump["career"]) > 0
    equips = [e for r in records for u in parse_skland_record(r, catalog).final_squad for e in u["equips"]]
    elite = [e for e in equips if e["elite"]]
    assert elite and all(e["item_id"].endswith("_e_b") for e in elite)
    assert all(not e["name"].startswith("chess_item") for e in elite)

