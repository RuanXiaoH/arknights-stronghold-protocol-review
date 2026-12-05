"""Unit tests for V1 domain models and round accounting identities."""

from stronghold_stats.models import MatchRecord, RoundRecord


def test_round_accounting_normal_strategy():
    rnd = RoundRecord(
        round_num=4,
        shop_tier=3,
        upgraded_to_tier=3,
        leaked_count=2,
        covered_count=0,
        gold_start=0,
        gold_base_earned=8,
        gold_extra_earned=3,
        gold_upgrade_spent=5,
        gold_refresh_spent=1,
        gold_operator_spent=3,
        gold_equipment_spent=1,
        gold_other_purchase_spent=0,
        gold_wasted=1,
        gold_carry_over=0,
        refresh_count=2,
        free_refresh_count=1,
        paid_refresh_count=1,
        covenant_stacks={"谢拉格": 12},
    )
    assert rnd.gold_earned_total == 11
    assert rnd.gold_purchase_total == 4
    assert rnd.gold_spent_total == 10
    assert rnd.balance_discrepancy == 0


def test_round_accounting_carry_over_strategy():
    rnd = RoundRecord(
        round_num=3,
        shop_tier=2,
        gold_start=2,
        gold_base_earned=7,
        gold_extra_earned=1,
        gold_refresh_spent=1,
        gold_operator_spent=6,
        gold_wasted=0,
        gold_carry_over=3,
    )
    assert rnd.gold_earned_total == 8
    assert rnd.gold_spent_total == 7
    assert rnd.balance_discrepancy == 0


def test_match_summary_and_roundtrip():
    r1 = RoundRecord(
        round_num=1,
        shop_tier=1,
        leaked_count=0,
        covered_count=0,
        gold_base_earned=5,
        gold_operator_spent=4,
        gold_wasted=1,
        covenant_stacks={"谢拉格": 0},
    )
    r2 = RoundRecord(
        round_num=2,
        shop_tier=2,
        upgraded_to_tier=2,
        leaked_count=1,
        covered_count=3,
        gold_base_earned=6,
        gold_extra_earned=2,
        gold_upgrade_spent=4,
        gold_refresh_spent=1,
        gold_equipment_spent=3,
        refresh_count=2,
        free_refresh_count=1,
        paid_refresh_count=1,
        covenant_stacks={"谢拉格": 5},
    )
    match = MatchRecord(
        match_id="m_test_001",
        started_at="2026-12-05 18:00:00",
        mode="coop",
        difficulty="绝境模拟",
        strategy="耶拉（谢拉格）",
        opening_covenants=["谢拉格", "灵巧"],
        banned_operators=["银灰"],
        result="win",
        final_round=2,
        primary_covenant="谢拉格",
        rounds=[r2, r1],  # out of order on purpose
    )
    summary = match.compute_summary()
    assert summary["total_leaked"] == 1
    assert summary["total_covered"] == 3
    assert summary["total_gold_earned"] == 13
    assert summary["total_gold_base"] == 11
    assert summary["total_gold_extra"] == 2
    assert summary["total_gold_upgrade"] == 4
    assert summary["total_gold_refresh"] == 1
    assert summary["total_gold_operator"] == 4
    assert summary["total_gold_equipment"] == 3
    assert summary["total_gold_wasted"] == 1
    assert summary["total_refresh_count"] == 2
    assert summary["upgrade_timeline"] == [{"round": 2, "tier": 2}]
    assert summary["max_balance_discrepancy"] == 0
    assert summary["final_primary_stack"] == 5

    restored = MatchRecord.from_dict(match.to_dict())
    assert restored.match_id == match.match_id
    assert [r.round_num for r in restored.rounds] == [1, 2]
    assert restored.compute_summary() == summary
