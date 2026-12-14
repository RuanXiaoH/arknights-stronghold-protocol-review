import struct
from pathlib import Path

import pytest

from stronghold_stats.models import MatchRecord
from stronghold_stats.net.damage import OTHER, damage_report, damage_stats
from stronghold_stats.net.framing import Frame
from stronghold_stats.net.match import MatchBuilder
from stronghold_stats.net.messages import decode_down_step, decode_down_steps, decode_up_step
from stronghold_stats.net.review import battles
from stronghold_stats.storage.db import MatchDatabase

ROOT = Path(__file__).resolve().parents[1]


def _actions(actions):
    out = struct.pack("!H", len(actions))
    for op, params in actions:
        out += struct.pack("!BH", op, len(params)) + b"".join(struct.pack("!i", p) for p in params)
    return out


def up(seq, uid, *hits):
    return Frame("up", 341, struct.pack("!iB", seq, uid) + _actions([(3, h) for h in hits]))


def board_step(seq, *rows):
    flat = [v for row in rows for v in row]
    return struct.pack("!ii", seq, 0) + _actions([(8, [1, 2, 3]), (20, flat)])


def test_decode_steps():
    msg = decode_up_step(up(7, 1, (100, 259, 1, 1), (5, -1, 0, 1)).body)
    assert msg.seq == 7 and msg.uid == 1
    assert [(d.amount, d.attacker, d.source, d.player) for d in msg.damage] == [(100, 259, 1, 1), (5, -1, 0, 1)]
    one = decode_down_step(board_step(3, (1, 22, 900)))
    assert one.steps[0].board == [(1, 22, 900)]
    batch = decode_down_steps(struct.pack("!H", 2) + board_step(4, (1, 22, 950)) + struct.pack("!ii", 5, 0)
                              + _actions([(8, [1, 2, 3])]))
    assert [s.board for s in batch.steps] == [[(1, 22, 950)], None]


def test_builder_accumulates_own_boss_damage():
    b = MatchBuilder()
    s = b.summary
    s.self_uid, s.stage_id = 1, "act3autochess_m11"
    s.squad = {"chess_char_2_02_a": "char_129_bluep"}
    b._pieces = {259: 22, 99: 152}
    b.feed(up(1, 1, (500, 259, 1, 1)))  # before the boss phase: ignored
    b._boss_round = 14
    b.feed(Frame("up", 341, up(2, 1, (100, 259, 1, 1)).body, time=10.0))
    b.feed(Frame("up", 341, up(2, 1, (100, 259, 1, 1)).body, time=10.0))  # resend
    b.feed(Frame("up", 341, up(3, 1, (300, 259, 1, 1), (40, 99, 1, 1), (7, -1, 0, 1),
                               (9, 555, 1, 1), (60, 1175, 1, 4)).body, time=12.5))
    b.feed(Frame("down", 348, board_step(9, (1, 22, 390), (1, 152, 40))))
    b.feed(Frame("down", 348, board_step(8, (1, 22, 1))))  # older snapshot: ignored
    boss = s.boss_damage[14]
    assert boss.units == {259: 400, 99: 40}
    assert boss.hits == {259: 2, 99: 1}
    assert boss.other == 16 and boss.teammates == {4: 60}
    assert boss.timeline[259] == [100, 0, 300]
    assert boss.board == {22: 390, 152: 40}
    assert boss.duration == 2.5

    rows = damage_stats(s)
    assert rows[0] == dict(char_id="char_129_bluep", name="蓝毒", damage=400, hits=2, dps=160.0)
    assert rows[1]["name"] == "棋子 #152" and rows[1]["dps"] == 16.0
    assert rows[2] == dict(char_id="", name=OTHER, damage=16, hits=None, dps=6.4)
    report = damage_report(s)["14"]
    assert report["teammates"] == {"4": 60} and report["total"] == 456
    assert report["board"][0] == dict(code=22, name="蓝毒", damage=390)


def test_network_report_keeps_damage_stats(tmp_path: Path):
    db = MatchDatabase(db_path=tmp_path / "stats.db", snapshots_dir=tmp_path / "snapshots")
    db.init_db()
    rows = [dict(char_id="char_129_bluep", name="蓝毒", damage=400, hits=2, dps=160.0)]
    match = MatchRecord(match_id="net_1", started_at="2026-12-10 04:11:55", ended_at="2026-12-10 04:40:00",
                        mode="solo", difficulty="", damage_stats=rows)
    db.save_network_report(match, {})
    assert db.get_match("net_1").damage_stats == rows
    match.damage_stats = []
    db.save_network_report(match, {})  # a re-import without damage keeps the old rows
    assert db.get_match("net_1").damage_stats == rows


def test_recorded_boss_damage():
    path = ROOT / "data/captures/20261210_041155.pcap"
    if not path.exists():
        pytest.skip("local recording unavailable")
    (m,) = battles(path)
    rows = damage_stats(m)
    assert sum(r["damage"] for r in rows) == 843806
    assert rows[0]["name"] == "蓝毒" and rows[0]["damage"] == 279235
    assert any(r["name"] == OTHER and r["damage"] == 7964 for r in rows)
    report = damage_report(m)["14"]
    assert report["seconds"] == pytest.approx(49.7, abs=0.1)
    assert [b["code"] for b in report["board"]] == [22, 26, 25]


def test_two_copies_of_an_operator_stay_apart():
    from types import SimpleNamespace
    from stronghold_stats.net.match import BossDamage

    boss = BossDamage(round=14, first=0.0, last=10.0)
    boss.units = {1103: 2_300_000, 918: 2_200_000, 713: 3_000_000}
    boss.pieces = {1103: 257, 918: 257, 713: 251}
    boss.teammates = {2: 7_000_000}
    battle = SimpleNamespace(stage_id="", squad={}, boss_damage={14: boss})
    units = damage_report(battle)["14"]["units"]
    assert [(u["code"], u["damage"]) for u in units] == [(251, 3_000_000), (257, 2_300_000), (257, 2_200_000)]
    assert [r["damage"] for r in damage_stats(battle)] == [3_000_000, 2_300_000, 2_200_000]


def test_battle_covenant_layers_are_decoded():
    body = struct.pack("!iB", 9, 3) + _actions([(12, (3, 16, 0, 2, 606)), (3, (100, 259, 1, 3))])
    msg = decode_up_step(body)
    assert msg.bonds == [(3, 16, 606)] and len(msg.damage) == 1


def test_r14_vision_counts_only_after_battle_layers():
    b = MatchBuilder()
    b.summary.self_uid = 3
    b._boss_round = 14
    b.ledger.rounds[14] = dict(battle_bonds={"16": dict(active=True, permanent=604, temporary=0, units=2)})
    b.feed(Frame("up", 341, struct.pack("!iB", 1, 3) + _actions([(12, (1, 16, 0, 2, 89))])))
    assert b.ledger.rounds[14]["battle_vision_end"] == 604  # a teammate's layers do not count
    b.feed(Frame("up", 341, struct.pack("!iB", 2, 3) + _actions([(12, (3, 16, 0, 3, 607))])))
    assert b.ledger.rounds[14]["battle_vision_end"] == 607


CAPTURE_1208 = ROOT / "data" / "captures" / "20261208_183101.pcap"


@pytest.mark.skipif(not CAPTURE_1208.exists(), reason="local recording")
def test_r14_vision_split_on_recording():
    (battle,) = [b for b in battles(CAPTURE_1208) if 14 in b.economy]
    row = battle.economy[14]
    assert row["vision_split"] == dict(battle=0, rest=6) and row["expected_vision"] == 2
