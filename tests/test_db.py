"""Unit tests for SQLite persistence and idempotent demo data seeding."""

from pathlib import Path

from stronghold_stats.models import MatchRecord, RoundRecord
from stronghold_stats.storage import MatchDatabase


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
