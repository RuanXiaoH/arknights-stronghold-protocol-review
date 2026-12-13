import re
import struct
from pathlib import Path
from types import SimpleNamespace

import pytest

from stronghold_stats.net.framing import Frame
from stronghold_stats.net.catalog import catalog_for
from stronghold_stats.net.ledger import Ledger
from stronghold_stats.net.review import battles

ROOT = Path(__file__).resolve().parents[1]


def test_catalog_uses_current_squad_only():
    battle = SimpleNamespace(stage_id="act3autochess_m11", squad={}, economy={
        1: dict(shelves=[], actions=[dict(code=n) for n in (0, 294, 306, 319, 419, 999)])
    })
    assert catalog_for(battle)["products"] == {319: "坚守盾牌", 419: "精锐乌萨斯呼吸器"}
    battle.squad = {"chess_char_6_diy1_a": "char_1041_angel2", "chess_char_2_01_a": "char_601_cguard"}
    products = catalog_for(battle)["products"]
    assert products[0] == "预备干员-近卫"
    assert products[294] == "新约能天使" and products[306] == "精锐新约能天使"
    battle.stage_id = "act4autochess_m11"
    assert catalog_for(battle) == {}


def test_pending_requests_and_dedup():
    ledger = Ledger()
    snap = dict(number=1, seat=1, gold=4, tier=1, bonds={}, seq=1)
    ledger.scene(SimpleNamespace(round=1, preparations=[snap], phase="prep"), 1)
    ledger.feed(Frame("up", 315, b""), 1)
    ledger.snapshot(dict(snap, seq=2))
    ledger.feed(Frame("up", 315, b""), 1)
    ledger.feed(Frame("up", 321, b""), 1)
    ledger.snapshot(dict(snap, seq=3, gold=3))
    row = ledger.rounds[1]
    assert [a["kind"] for a in row["actions"]] == ["free", "unknown"]
    assert row["partial"] and row["actions"][1]["delta"] is None
    msg = Frame("up", 339, struct.pack("!iHHBBhh", 42, 1, 1, 0, 13, 1, 7))
    ledger.feed(msg, 1)
    ledger.feed(msg, 1)
    assert len(row["changes"]) == 1


@pytest.mark.parametrize("file,lengths", [
    ("20261208_183101.pcap", [12, 15]),
    ("20261210_041155.pcap", [14]),
])
def test_recorded_ledgers(file, lengths):
    path = ROOT / "data/captures" / file
    if not path.exists():
        pytest.skip("local recording unavailable")
    matches = battles(path)
    assert [len(m.economy) for m in matches] == lengths
    payouts = {12: {4: 2, 5: 2, 10: 1, 12: 2}, 15: {4: 3, 10: 1, 12: 2}, 14: {4: 1, 5: 1}}
    for m in matches:
        assert {n: row["expected_bounty"] for n, row in m.economy.items()
                if "expected_bounty" in row} == payouts[m.last_round]
        catalog = catalog_for(m)
        assert len(catalog["bonds"]) == 26 and catalog["bonds"][16] == "远见"
        assert all(g["code"] in catalog["products"] for r in m.economy.values()
                   for s in r["shelves"] for g in s["goods"])
        assert all(a["code"] in catalog["products"] for r in m.economy.values()
                   for a in r["actions"] if a["kind"] in ("sell", "consume"))
        assert not m.decode_errors
        assert m.economy[1]["opening"] == 4
        assert all(r["battle_bonds"] and r["closing"] is not None for r in m.economy.values())
        for r in m.economy.values():
            shelves = r["shelves"]
            assert shelves[0]["source"] == "opening"
            assert "opening_bonds" not in r
            for kind in ("pick", "buy"):
                selected = [g["code"] for s in shelves if (s["source"] == "pick") == (kind == "pick")
                            for g in s["goods"] if g["selected"]]
                assert sorted(selected) == sorted(a["code"] for a in r["actions"] if a["kind"] == kind)
            assert all(len(s["goods"]) == 3 for s in shelves if s["source"] == "pick")
            assert sum(s["source"] in ("refresh", "free") for s in shelves) == sum(
                a["kind"] in ("refresh", "free") for a in r["actions"])
    if len(matches) != 1:
        assert catalog_for(matches[1])["products"][42] == "黍"
        actions = [a for m in matches for row in m.economy.values() for a in row["actions"]]
        assert sum(a["vision"] for a in actions) == 20
        assert sum(a["income"] for a in actions if a["kind"] == "consume") == 52
        assert matches[1].economy[14]["expected_vision"] == 2
        assert sum(a["kind"] == "buy" and a["delta"] == 0 and a["cost"] == 2
                   and a["income"] == 2 for a in actions) == 3
        assert any(r["partial"] for m in matches for r in m.economy.values())
        return
    assert [catalog["products"][k] for k in (168, 319, 116, 228, 152)] == [
        "摆渡人", "坚守盾牌", "慕斯", "仇白", "霍尔海雅"]
    assert [a["code"] for a in matches[0].economy[2]["actions"] if a["kind"] == "sell"] == [168]
    text = (ROOT / "docs/protocol_solo_capture_20261210.md").read_text(encoding="utf8")
    money, bonds = [
        [list(map(int, line.split(","))) for line in block.splitlines()[1:]]
        for block in re.findall(r"```csv\n(.*?)```", text, re.S)
    ]
    assert len(money) == len(bonds) == 14
    for n, row in matches[0].economy.items():
        def stats(kind):
            ops = [a for a in row["actions"] if a["kind"] == kind]
            return len(ops), sum(abs(a["delta"]) for a in ops)

        assert row["difference"] == 0
        assert [n, row["opening"], row["closing"], row["tier"], *stats("buy"),
                *stats("sell"), *stats("refresh"), stats("free")[0], stats("pick")[0],
                stats("upgrade")[1]] == money[n-1]
        assert [n, *[row["battle_bonds"][k]["permanent"] for k in ("11", "13")]] == bonds[n-1]
    choices = [s for s in matches[0].economy[6]["shelves"] if s["source"] == "pick"]
    assert [g["code"] for s in choices for g in s["goods"] if g["selected"]] == [228, 152]
