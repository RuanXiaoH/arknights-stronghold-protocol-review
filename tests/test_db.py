"""Unit tests for SQLite persistence and idempotent demo data seeding."""

import sqlite3
from pathlib import Path

import pytest

from stronghold_stats.models import MatchRecord, RoundRecord
from stronghold_stats.storage import MIN_OPERATOR_PICKS, MatchDatabase


@pytest.mark.parametrize("capture_first", [False, True])
def test_complete_capture_takes_priority_in_detail_list_and_overview(tmp_path, capture_first):
    db = MatchDatabase(tmp_path / "stats.db", tmp_path / "snapshots")
    db.init_db()
    common = dict(match_id="net_123", started_at="2026-12-05 10:00:00", mode="solo")
    skland = MatchRecord(**common, final_round=2, result="loss", duration_sec=90,
                         skland_total_gold_spent=55, kill_count=120, skland_synced=True,
                         final_covenants={"灵巧": 7},
                         final_squad=[{"char_id": "char_1", "skill_name": "技能", "equips": []}])
    capture = MatchRecord(**common, final_round=1, result="win", duration_sec=75)
    shop = dict(difference=0, partial=False, actions=[
        {"kind": "buy", "delta": 0, "cost": 2}, {"kind": "refresh", "delta": -1},
        {"kind": "sell", "delta": 3},
    ])
    metadata = dict(mode="solo", result="win", final_round=1, duration_sec=75)
    report = dict(settled=True, match=metadata, rows=[dict(number=1, shop=shop)],
                  settlement=dict(
                      lineup=dict(board=[dict(code=8, equipment=[319])]),
                      bonds={"11": dict(active=True, permanent=10)},
                  ),
                  catalog=dict(units={"8": dict(char_id="char_1", name="测试干员")},
                               products={"319": "坚守盾牌"}, bonds={"11": "精准"}))
    if capture_first:
        db.save_network_report(capture, report)
        db.save_match(skland)
    else:
        db.save_match(skland)
        db.save_network_report(capture, report)

    match = db.get_match(capture.match_id)
    assert (match.result, match.final_round, match.duration_sec) == ("win", 1, 75)
    assert (match.total_gold_spent, match.kill_count) == (3, 120)
    assert match.to_dict()["total_gold_spent"] == 3
    assert match.skland_total_gold_spent == 55 and match.skland_synced
    assert match.final_covenants == {"精准": 10}
    assert match.final_squad[0]["skill_name"] == "技能"
    assert match.final_squad[0]["equips"] == [{"name": "坚守盾牌"}]
    assert db.list_matches(result="win")[0]["total_gold_spent"] == 3
    assert db.list_matches(result="loss") == []
    assert db.compute_overview_stats()["totals"]["avg_gold_spent"] == 3
    assert db.get_match(capture.match_id, prefer_capture=False).final_covenants == {"灵巧": 7}

    shop["partial"] = True
    db.save_network_report(capture, report)
    assert db.get_match(capture.match_id).total_gold_spent == 55
    shop.update(partial=False, actions=[])
    db.save_network_report(capture, report)
    assert db.get_match(capture.match_id).total_gold_spent == 0


def test_db_crud_and_filters(tmp_path: Path):
    db = MatchDatabase(
        db_path=tmp_path / "stats.db",
        snapshots_dir=tmp_path / "snapshots",
    )
    db.init_db()

    m1 = MatchRecord(
        match_id="real_001",
        started_at="2026-12-05 10:00:00",
        mode="coop",
        difficulty="绝境模拟",
        strategy="耶拉（谢拉格）",
        opening_covenants=["谢拉格", "灵巧"],
        banned_operators=["维什戴尔"],
        result="win",
        final_round=1,
        primary_covenant="谢拉格",
        rounds=[
            RoundRecord(
                round_num=1,
                shop_tier=1,
                gold_base_earned=5,
                gold_operator_spent=5,
                covenant_stacks={"谢拉格": 2},
            )
        ],
    )
    db.save_match(m1)

    loaded = db.get_match("real_001")
    assert loaded is not None
    assert loaded.strategy == "耶拉（谢拉格）"
    assert loaded.opening_covenants == ["谢拉格", "灵巧"]
    assert len(loaded.rounds) == 1

    assert len(db.list_matches(include_demo=False, mode="coop")) == 1
    assert len(db.list_matches(include_demo=False, mode="solo")) == 0
    assert len(db.list_matches(include_demo=False, strategy="谢拉格")) == 1
    assert len(db.list_matches(include_demo=False, strategy="维多利亚")) == 0

    assert db.delete_match("real_001") is True
    assert db.get_match("real_001") is None
    assert db.delete_match("real_001") is False


def test_demo_seeder_idempotent_and_balanced(tmp_path: Path):
    db = MatchDatabase(
        db_path=tmp_path / "stats.db",
        snapshots_dir=tmp_path / "snapshots",
    )
    db.ensure_demo_data()
    db.ensure_demo_data()  # idempotent second call

    items = db.list_matches(include_demo=True)
    assert len(items) == 2

    for item in items:
        match = db.get_match(item["match_id"])
        assert match is not None
        assert match.compute_summary()["max_balance_discrepancy"] == 0
        for rnd in match.rounds:
            assert rnd.snapshot_path is not None
            snap_file = tmp_path / "snapshots" / rnd.snapshot_path
            assert snap_file.is_file()
            assert snap_file.stat().st_size > 1000


def test_migrate_legacy_db_adds_title_and_damage_stats(tmp_path: Path):
    db_path = tmp_path / "legacy.db"
    snaps_dir = tmp_path / "snapshots"

    # Build a pre-v2.1 matches table without title_id and damage_stats_json
    with sqlite3.connect(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE matches (
                match_id TEXT PRIMARY KEY,
                started_at TEXT NOT NULL,
                ended_at TEXT,
                mode TEXT NOT NULL DEFAULT 'coop',
                difficulty TEXT NOT NULL DEFAULT '常规模拟',
                strategy TEXT NOT NULL DEFAULT '',
                strategy_initiator TEXT NOT NULL DEFAULT '',
                duration_sec INTEGER NOT NULL DEFAULT 0,
                can_carry_gold INTEGER NOT NULL DEFAULT 0,
                opening_covenants_json TEXT NOT NULL DEFAULT '[]',
                banned_operators_json TEXT NOT NULL DEFAULT '[]',
                banned_core_covenants_json TEXT NOT NULL DEFAULT '[]',
                banned_extra_covenants_json TEXT NOT NULL DEFAULT '[]',
                boss_name TEXT NOT NULL DEFAULT '',
                secret_boss_name TEXT NOT NULL DEFAULT '',
                skland_total_gold_spent INTEGER,
                kill_count INTEGER,
                result TEXT NOT NULL DEFAULT 'unknown',
                final_round INTEGER NOT NULL DEFAULT 0,
                primary_covenant TEXT NOT NULL DEFAULT '',
                skland_synced INTEGER NOT NULL DEFAULT 0,
                final_covenants_json TEXT NOT NULL DEFAULT '{}',
                active_non_stack_covenants_json TEXT NOT NULL DEFAULT '[]',
                final_squad_json TEXT NOT NULL DEFAULT '[]',
                is_demo INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE rounds (
                match_id TEXT NOT NULL,
                round_num INTEGER NOT NULL,
                shop_tier INTEGER NOT NULL DEFAULT 1,
                upgraded_to_tier INTEGER,
                leaked_count INTEGER NOT NULL DEFAULT 0,
                covered_count INTEGER NOT NULL DEFAULT 0,
                gold_start INTEGER NOT NULL DEFAULT 0,
                starting_gold INTEGER NOT NULL DEFAULT 0,
                gold_base_earned INTEGER NOT NULL DEFAULT 0,
                gold_extra_earned INTEGER NOT NULL DEFAULT 0,
                gold_upgrade_spent INTEGER NOT NULL DEFAULT 0,
                gold_refresh_spent INTEGER NOT NULL DEFAULT 0,
                gold_operator_spent INTEGER NOT NULL DEFAULT 0,
                gold_equipment_spent INTEGER NOT NULL DEFAULT 0,
                gold_other_purchase_spent INTEGER NOT NULL DEFAULT 0,
                gold_wasted INTEGER NOT NULL DEFAULT 0,
                gold_carry_over INTEGER NOT NULL DEFAULT 0,
                refresh_count INTEGER NOT NULL DEFAULT 0,
                free_refresh_count INTEGER NOT NULL DEFAULT 0,
                paid_refresh_count INTEGER NOT NULL DEFAULT 0,
                covenant_stacks_json TEXT NOT NULL DEFAULT '{}',
                snapshot_path TEXT,
                PRIMARY KEY (match_id, round_num)
            );
            INSERT INTO matches (match_id, started_at, result, final_round)
            VALUES ('legacy_001', '2026-12-01 12:00:00', 'win', 15);
            """
        )

    db = MatchDatabase(db_path=db_path, snapshots_dir=snaps_dir)

    # Reading before migration must remain backward-compatible
    pre = db.get_match("legacy_001")
    assert pre is not None
    assert pre.title_id == ""
    assert pre.damage_stats == []

    # Migration via init_db must be idempotent
    db.init_db()
    db.init_db()

    with sqlite3.connect(db_path) as conn:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(matches)").fetchall()}
    assert "title_id" in cols
    assert "damage_stats_json" in cols

    legacy = db.get_match("legacy_001")
    assert legacy is not None
    assert legacy.title_id == ""
    assert legacy.damage_stats == []

    # Save and reload new fields including reserved damage_stats
    damage_rows = [
        {"char_id": "char_1035_wisdel", "name": "维什戴尔", "damage": 128400, "dps": 412.5},
        {"char_id": "char_4087_ines", "name": "伊内丝", "damage": 42000, "dps": None},
    ]
    new_match = MatchRecord(
        match_id="v21_001",
        started_at="2026-12-07 18:00:00",
        result="win",
        final_round=15,
        title_id="comment_11",
        damage_stats=damage_rows,
    )
    db.save_match(new_match)

    reloaded = db.get_match("v21_001")
    assert reloaded is not None
    assert reloaded.title_id == "comment_11"
    assert reloaded.damage_stats == damage_rows
    as_dict = reloaded.to_dict()
    assert as_dict["title_id"] == "comment_11"
    assert as_dict["damage_stats"] == damage_rows
    restored = MatchRecord.from_dict(as_dict)
    assert restored.title_id == "comment_11"
    assert restored.damage_stats == damage_rows


def test_overview_round_distribution_boss_kills_and_recent_trend_title(tmp_path: Path):
    db = MatchDatabase(db_path=tmp_path / "stats.db", snapshots_dir=tmp_path / "snaps")
    db.init_db()

    empty_ov = db.compute_overview_stats(include_demo=False)
    assert empty_ov["round_distribution"] == []
    assert empty_ov["totals"]["boss_kill_matches"] == 0
    assert empty_ov["totals"]["secret_boss_kills"] == 0
    assert empty_ov["operator_winrates"] == []
    assert empty_ov["tier_timing"]["sample"] == {"wins": 0, "losses": 0}
    assert empty_ov["tier_timing"]["curve"] == []
    assert empty_ov["tier_timing"]["reach"] == [
        {"tier": t, "win_avg_round": None, "loss_avg_round": None, "win_n": 0, "loss_n": 0}
        for t in range(2, 7)
    ]

    matches = [
        MatchRecord(
            match_id="m_r3_loss",
            started_at="2026-12-07 10:00:00",
            result="loss",
            final_round=3,
            boss_name="假想敌：茧（未击杀）",
            title_id="",
        ),
        MatchRecord(
            match_id="m_r9_loss_1",
            started_at="2026-12-07 11:00:00",
            result="loss",
            final_round=9,
            boss_name="",
            title_id="comment_5",
        ),
        MatchRecord(
            match_id="m_r9_loss_2",
            started_at="2026-12-07 12:00:00",
            result="loss",
            final_round=9,
            boss_name="假想敌：胄",
            title_id="comment_8",
        ),
        MatchRecord(
            match_id="m_r9_win",
            started_at="2026-12-07 13:00:00",
            result="win",
            final_round=9,
            boss_name="假想敌：胄 / 假想敌：铳",
            secret_boss_name="假想敌：管",
            title_id="comment_11",
        ),
        MatchRecord(
            match_id="m_r15_win",
            started_at="2026-12-07 14:00:00",
            result="win",
            final_round=15,
            boss_name="“萨米的意志”",
            secret_boss_name="假想敌：茧（未击杀）",
            title_id="comment_4",
        ),
    ]
    for m in matches:
        db.save_match(m)

    ov = db.compute_overview_stats(include_demo=False)
    rdist = ov["round_distribution"]
    assert [row["round"] for row in rdist] == list(range(1, 16))
    by_r = {row["round"]: row for row in rdist}
    assert by_r[1] == {"round": 1, "wins": 0, "losses": 0}
    assert by_r[3] == {"round": 3, "wins": 0, "losses": 1}
    assert by_r[6] == {"round": 6, "wins": 0, "losses": 0}
    assert by_r[9] == {"round": 9, "wins": 1, "losses": 2}
    assert by_r[14] == {"round": 14, "wins": 0, "losses": 0}
    assert by_r[15] == {"round": 15, "wins": 1, "losses": 0}

    # 3 matches killed a normal boss (m_r9_loss_2, m_r9_win counted once, m_r15_win)
    assert ov["totals"]["boss_kill_matches"] == 3
    assert ov["totals"]["secret_boss_kills"] == 1

    assert [t["title_id"] for t in ov["recent_trend"]] == [
        "",
        "comment_5",
        "comment_8",
        "comment_11",
        "comment_4",
    ]


def test_overview_covenants_merge_stacking_and_non_stacking(tmp_path: Path):
    db = MatchDatabase(db_path=tmp_path / "stats.db", snapshots_dir=tmp_path / "snaps")
    db.init_db()
    rows = [
        ("c1", {"灵巧": 300, "精准": 0}, ["绝技"]),
        ("c2", {"灵巧": 100}, ["绝技", "精准"]),  # old sync misfiled 精准 as non-stack
        ("c3", {}, []),  # no covenant data: not in the denominator
    ]
    for mid, final, extra in rows:
        db.save_match(
            MatchRecord(
                match_id=mid,
                started_at="2026-12-07 10:00:00",
                result="loss",
                final_round=9,
                final_covenants=final,
                active_non_stack_covenants=extra,
            )
        )

    ov = db.compute_overview_stats(include_demo=False)
    assert ov["covenant_matches"] == 2
    assert ov["covenants"] == [
        {"covenant": "灵巧", "count": 2, "rate": 1.0, "avg_stack": 200.0, "max_stack": 300, "stacking": True},
        {"covenant": "绝技", "count": 2, "rate": 1.0, "avg_stack": None, "max_stack": None, "stacking": False},
    ]


def test_overview_tier_timing_win_loss_grouping(tmp_path: Path):
    db = MatchDatabase(db_path=tmp_path / "stats.db", snapshots_dir=tmp_path / "snaps")
    db.init_db()

    def _mk_rounds(tiers: list[int]) -> list[RoundRecord]:
        return [RoundRecord(round_num=idx + 1, shop_tier=t) for idx, t in enumerate(tiers)]

    # Matches with local rounds
    db.save_match(
        MatchRecord(
            match_id="win_fast",
            started_at="2026-12-07 10:00:00",
            result="win",
            final_round=7,
            rounds=_mk_rounds([1, 2, 2, 3, 4, 5, 6]),
        )
    )
    db.save_match(
        MatchRecord(
            match_id="win_slow",
            started_at="2026-12-07 11:00:00",
            result="win",
            final_round=7,
            rounds=_mk_rounds([1, 1, 2, 3, 3, 4, 5]),
        )
    )
    db.save_match(
        MatchRecord(
            match_id="loss_local",
            started_at="2026-12-07 12:00:00",
            result="loss",
            final_round=5,
            rounds=_mk_rounds([1, 1, 1, 2, 3]),
        )
    )
    # Skland-only matches without local rounds must NOT enter tier_timing
    db.save_match(
        MatchRecord(
            match_id="skland_only_win",
            started_at="2026-12-07 13:00:00",
            result="win",
            final_round=15,
            rounds=[],
        )
    )
    db.save_match(
        MatchRecord(
            match_id="skland_only_loss",
            started_at="2026-12-07 14:00:00",
            result="loss",
            final_round=10,
            rounds=[],
        )
    )

    tt = db.compute_overview_stats(include_demo=False)["tier_timing"]
    assert tt["sample"] == {"wins": 2, "losses": 1}

    curve_by_r = {c["round"]: c for c in tt["curve"]}
    assert list(curve_by_r.keys()) == [1, 2, 3, 4, 5, 6, 7]
    assert curve_by_r[1] == {"round": 1, "win_avg_tier": 1.0, "loss_avg_tier": 1.0, "win_n": 2, "loss_n": 1}
    assert curve_by_r[2] == {"round": 2, "win_avg_tier": 1.5, "loss_avg_tier": 1.0, "win_n": 2, "loss_n": 1}
    assert curve_by_r[5] == {"round": 5, "win_avg_tier": 3.5, "loss_avg_tier": 3.0, "win_n": 2, "loss_n": 1}
    assert curve_by_r[6] == {"round": 6, "win_avg_tier": 4.5, "loss_avg_tier": None, "win_n": 2, "loss_n": 0}
    assert curve_by_r[7] == {"round": 7, "win_avg_tier": 5.5, "loss_avg_tier": None, "win_n": 2, "loss_n": 0}

    assert tt["reach"] == [
        {"tier": 2, "win_avg_round": 2.5, "loss_avg_round": 4.0, "win_n": 2, "loss_n": 1},
        {"tier": 3, "win_avg_round": 4.0, "loss_avg_round": 5.0, "win_n": 2, "loss_n": 1},
        {"tier": 4, "win_avg_round": 5.5, "loss_avg_round": None, "win_n": 2, "loss_n": 0},
        {"tier": 5, "win_avg_round": 6.5, "loss_avg_round": None, "win_n": 2, "loss_n": 0},
        {"tier": 6, "win_avg_round": 7.0, "loss_avg_round": None, "win_n": 1, "loss_n": 0},
    ]


def test_overview_operator_winrates_threshold_and_sorting(tmp_path: Path):
    assert MIN_OPERATOR_PICKS == 3
    db = MatchDatabase(db_path=tmp_path / "stats.db", snapshots_dir=tmp_path / "snaps")
    db.init_db()

    def _op(cid: str, name: str, upgraded: bool = False) -> dict:
        return {
            "char_id": cid,
            "name": name,
            "avatar_url": f"https://example.com/{cid}.png",
            "is_upgraded": upgraded,
        }

    # 5 wins + 2 losses to test threshold (< 3 excluded) and sort order (-win_rate, -picks)
    match_specs = [
        ("m1", "win", [_op("c_a", "干员A", True), _op("c_b", "干员B", True), _op("c_c", "干员C", True), _op("c_d", "干员D", True), _op("c_e", "干员E", False)]),
        ("m2", "win", [_op("c_a", "干员A", False), _op("c_b", "干员B", False), _op("c_c", "干员C", True), _op("c_d", "干员D", True), _op("c_e", "干员E", False)]),
        ("m3", "win", [_op("c_c", "干员C", True), _op("c_d", "干员D", True)]),
        ("m4", "win", [_op("c_c", "干员C", True)]),
        ("m5", "win", [_op("c_c", "干员C", False)]),
        ("m6", "loss", [_op("c_b", "干员B", False), _op("c_e", "干员E", False)]),
        ("m7", "loss", [_op("c_e", "干员E", False)]),
    ]
    for idx, (mid, res, squad) in enumerate(match_specs):
        db.save_match(
            MatchRecord(
                match_id=mid,
                started_at=f"2026-12-07 1{idx}:00:00",
                result=res,
                final_round=15 if res == "win" else 10,
                final_squad=squad,
            )
        )

    op_wr = db.compute_overview_stats(include_demo=False)["operator_winrates"]
    # c_a has only 2 picks (< MIN_OPERATOR_PICKS=3) -> excluded
    assert [row["char_id"] for row in op_wr] == ["c_c", "c_d", "c_b", "c_e"]
    assert op_wr[0] == {
        "char_id": "c_c",
        "name": "干员C",
        "avatar_url": "https://example.com/c_c.png",
        "picks": 5,
        "wins": 5,
        "win_rate": 1.0,
        "upgrade_rate": 0.8,
    }
    assert op_wr[1]["picks"] == 3 and op_wr[1]["win_rate"] == 1.0
    assert op_wr[2]["picks"] == 3 and op_wr[2]["win_rate"] == round(2 / 3, 4)
    assert op_wr[3]["picks"] == 4 and op_wr[3]["win_rate"] == 0.5


def test_normal_enemy_total_roundtrip(tmp_path: Path):
    db = MatchDatabase(db_path=tmp_path / "stats.db", snapshots_dir=tmp_path / "snaps")
    db.init_db()
    m = MatchRecord(
        match_id="m_rel_cover",
        started_at="2026-12-07 15:15:11",
        mode="coop",
        result="win",
        final_round=15,
        kill_count=285,
        normal_enemy_total=278,
        rounds=[RoundRecord(round_num=1, leaked_count=43)],
    )
    db.save_match(m)
    loaded = db.get_match("m_rel_cover")
    assert loaded is not None
    assert loaded.normal_enemy_total == 278
    assert loaded.to_dict()["normal_enemy_total"] == 278
    assert loaded.compute_summary()["normal_enemy_total"] == 278
