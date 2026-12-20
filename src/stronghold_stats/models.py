"""V1 domain models and accounting summary helpers for Stronghold Protocol."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

# Covenants that activate without stacking layers (Skland lists them with layer 0).
NON_STACKING_COVENANTS: frozenset[str] = frozenset({"绝技", "协防干员", "调和", "独行"})


@dataclass(slots=True)
class RoundRecord:
    """Per-round metrics for a Stronghold Protocol match."""

    round_num: int
    shop_tier: int = 1
    upgraded_to_tier: int | None = None
    leaked_count: int = 0
    covered_count: int = 0
    gold_start: int = 0
    starting_gold: int = 0
    gold_base_earned: int = 0
    gold_extra_earned: int = 0
    gold_upgrade_spent: int = 0
    gold_refresh_spent: int = 0
    gold_operator_spent: int = 0
    gold_equipment_spent: int = 0
    gold_other_purchase_spent: int = 0
    gold_wasted: int = 0
    gold_carry_over: int = 0
    refresh_count: int = 0
    free_refresh_count: int = 0
    paid_refresh_count: int = 0
    covenant_stacks: dict[str, int] = field(default_factory=dict)
    snapshot_path: str | None = None

    @property
    def gold_earned_total(self) -> int:
        return self.gold_base_earned + self.gold_extra_earned

    @property
    def gold_purchase_total(self) -> int:
        return (
            self.gold_operator_spent
            + self.gold_equipment_spent
            + self.gold_other_purchase_spent
        )

    @property
    def gold_spent_total(self) -> int:
        return (
            self.gold_upgrade_spent
            + self.gold_refresh_spent
            + self.gold_purchase_total
        )

    @property
    def balance_discrepancy(self) -> int:
        """Accounting identity check: 0 means income and outflow balance exactly."""
        available = self.gold_start + self.gold_earned_total
        accounted = self.gold_spent_total + self.gold_wasted + self.gold_carry_over
        return available - accounted

    def to_dict(self) -> dict[str, Any]:
        return {
            "round_num": self.round_num,
            "shop_tier": self.shop_tier,
            "upgraded_to_tier": self.upgraded_to_tier,
            "leaked_count": self.leaked_count,
            "covered_count": self.covered_count,
            "gold_start": self.gold_start,
            "starting_gold": self.starting_gold or self.gold_base_earned,
            "gold_base_earned": self.gold_base_earned,
            "gold_extra_earned": self.gold_extra_earned,
            "gold_earned_total": self.gold_earned_total,
            "gold_upgrade_spent": self.gold_upgrade_spent,
            "gold_refresh_spent": self.gold_refresh_spent,
            "gold_operator_spent": self.gold_operator_spent,
            "gold_equipment_spent": self.gold_equipment_spent,
            "gold_other_purchase_spent": self.gold_other_purchase_spent,
            "gold_purchase_total": self.gold_purchase_total,
            "gold_spent_total": self.gold_spent_total,
            "gold_wasted": self.gold_wasted,
            "gold_carry_over": self.gold_carry_over,
            "refresh_count": self.refresh_count,
            "free_refresh_count": self.free_refresh_count,
            "paid_refresh_count": self.paid_refresh_count,
            "covenant_stacks": dict(self.covenant_stacks),
            "snapshot_path": self.snapshot_path,
            "balance_discrepancy": self.balance_discrepancy,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RoundRecord:
        return cls(
            round_num=int(data["round_num"]),
            shop_tier=int(data.get("shop_tier", 1)),
            upgraded_to_tier=(
                int(data["upgraded_to_tier"])
                if data.get("upgraded_to_tier") is not None
                else None
            ),
            leaked_count=int(data.get("leaked_count", 0)),
            covered_count=int(data.get("covered_count", 0)),
            gold_start=int(data.get("gold_start", 0)),
            starting_gold=int(data.get("starting_gold", data.get("gold_base_earned", 0))),
            gold_base_earned=int(data.get("gold_base_earned", 0)),
            gold_extra_earned=int(data.get("gold_extra_earned", 0)),
            gold_upgrade_spent=int(data.get("gold_upgrade_spent", 0)),
            gold_refresh_spent=int(data.get("gold_refresh_spent", 0)),
            gold_operator_spent=int(data.get("gold_operator_spent", 0)),
            gold_equipment_spent=int(data.get("gold_equipment_spent", 0)),
            gold_other_purchase_spent=int(data.get("gold_other_purchase_spent", 0)),
            gold_wasted=int(data.get("gold_wasted", 0)),
            gold_carry_over=int(data.get("gold_carry_over", 0)),
            refresh_count=int(data.get("refresh_count", 0)),
            free_refresh_count=int(data.get("free_refresh_count", 0)),
            paid_refresh_count=int(data.get("paid_refresh_count", 0)),
            covenant_stacks={
                str(k): int(v) for k, v in (data.get("covenant_stacks") or {}).items()
            },
            snapshot_path=data.get("snapshot_path"),
        )


@dataclass(slots=True)
class MatchRecord:
    """Full match record combining real-time captured stats and optional Skland sync data."""

    match_id: str
    started_at: str
    ended_at: str | None = None
    mode: str = "coop"
    difficulty: str = "常规模拟"
    strategy: str = ""
    strategy_initiator: str = ""
    duration_sec: int = 0
    can_carry_gold: bool = False
    opening_covenants: list[str] = field(default_factory=list)
    banned_operators: list[str] = field(default_factory=list)
    banned_core_covenants: list[str] = field(default_factory=list)
    banned_extra_covenants: list[str] = field(default_factory=list)
    boss_name: str = ""
    secret_boss_name: str = ""
    skland_total_gold_spent: int | None = None
    kill_count: int | None = None
    normal_enemy_total: int | None = None
    result: str = "unknown"
    final_round: int = 0
    primary_covenant: str = ""
    skland_synced: bool = False
    final_covenants: dict[str, int] = field(default_factory=dict)
    active_non_stack_covenants: list[str] = field(default_factory=list)
    final_squad: list[dict[str, Any]] = field(default_factory=list)
    title_id: str = ""
    damage_stats: list[dict[str, Any]] = field(default_factory=list)
    is_demo: bool = False
    rounds: list[RoundRecord] = field(default_factory=list)
    capture_gold_spent: int | None = None
    capture_final_squad: bool = False
    capture_final_covenants: bool = False

    @property
    def total_gold_spent(self) -> int | None:
        if self.capture_gold_spent is not None:
            return self.capture_gold_spent
        return self.skland_total_gold_spent

    def compute_summary(self) -> dict[str, Any]:
        ordered = sorted(self.rounds, key=lambda r: r.round_num)
        upgrade_timeline = [
            {"round": r.round_num, "tier": r.upgraded_to_tier}
            for r in ordered
            if r.upgraded_to_tier is not None
        ]
        max_discrepancy = (
            max((abs(r.balance_discrepancy) for r in ordered), default=0)
        )

        final_primary_stack = 0
        if self.primary_covenant:
            if self.primary_covenant in self.final_covenants:
                final_primary_stack = int(self.final_covenants[self.primary_covenant])
            elif ordered:
                final_primary_stack = int(
                    ordered[-1].covenant_stacks.get(self.primary_covenant, 0)
                )

        total_base = sum(r.gold_base_earned for r in ordered)
        total_extra = sum(r.gold_extra_earned for r in ordered)
        total_upgrade = sum(r.gold_upgrade_spent for r in ordered)
        total_refresh = sum(r.gold_refresh_spent for r in ordered)
        total_operator = sum(r.gold_operator_spent for r in ordered)
        total_equipment = sum(r.gold_equipment_spent for r in ordered)
        total_other_purchase = sum(r.gold_other_purchase_spent for r in ordered)
        total_wasted = sum(r.gold_wasted for r in ordered)

        return {
            "total_leaked": sum(r.leaked_count for r in ordered),
            "total_covered": sum(r.covered_count for r in ordered),
            "total_gold_earned": total_base + total_extra,
            "total_gold_base": total_base,
            "total_gold_extra": total_extra,
            "total_gold_upgrade": total_upgrade,
            "total_gold_refresh": total_refresh,
            "total_gold_operator": total_operator,
            "total_gold_equipment": total_equipment,
            "total_gold_other_purchase": total_other_purchase,
            "total_gold_purchase": (
                total_operator + total_equipment + total_other_purchase
            ),
            "total_gold_spent": (
                total_upgrade
                + total_refresh
                + total_operator
                + total_equipment
                + total_other_purchase
            ),
            "total_gold_wasted": total_wasted,
            "total_refresh_count": sum(r.refresh_count for r in ordered),
            "total_free_refresh": sum(r.free_refresh_count for r in ordered),
            "total_paid_refresh": sum(r.paid_refresh_count for r in ordered),
            "upgrade_timeline": upgrade_timeline,
            "max_shop_tier": max((r.shop_tier for r in ordered), default=1),
            "max_balance_discrepancy": max_discrepancy,
            "final_primary_stack": final_primary_stack,
            "round_count": len(ordered),
            "banned_core_covenants": list(self.banned_core_covenants),
            "banned_extra_covenants": list(self.banned_extra_covenants),
            "boss_name": self.boss_name,
            "secret_boss_name": self.secret_boss_name,
            "skland_total_gold_spent": self.skland_total_gold_spent,
            "kill_count": self.kill_count,
            "normal_enemy_total": self.normal_enemy_total,
            "duration_sec": self.duration_sec,
            "strategy_initiator": self.strategy_initiator,
            "active_non_stack_covenants": list(self.active_non_stack_covenants),
        }

    def to_dict(self) -> dict[str, Any]:
        ordered = sorted(self.rounds, key=lambda r: r.round_num)
        return {
            "match_id": self.match_id,
            "started_at": self.started_at,
            "ended_at": self.ended_at,
            "mode": self.mode,
            "difficulty": self.difficulty,
            "strategy": self.strategy,
            "strategy_initiator": self.strategy_initiator,
            "duration_sec": self.duration_sec,
            "can_carry_gold": self.can_carry_gold,
            "opening_covenants": list(self.opening_covenants),
            "banned_operators": list(self.banned_operators),
            "banned_core_covenants": list(self.banned_core_covenants),
            "banned_extra_covenants": list(self.banned_extra_covenants),
            "boss_name": self.boss_name,
            "secret_boss_name": self.secret_boss_name,
            "skland_total_gold_spent": self.skland_total_gold_spent,
            "total_gold_spent": self.total_gold_spent,
            "capture_gold_spent": self.capture_gold_spent,
            "capture_final_squad": self.capture_final_squad,
            "capture_final_covenants": self.capture_final_covenants,
            "kill_count": self.kill_count,
            "normal_enemy_total": self.normal_enemy_total,
            "result": self.result,
            "final_round": self.final_round or (ordered[-1].round_num if ordered else 0),
            "primary_covenant": self.primary_covenant,
            "skland_synced": self.skland_synced,
            "final_covenants": dict(self.final_covenants),
            "active_non_stack_covenants": list(self.active_non_stack_covenants),
            "final_squad": list(self.final_squad),
            "title_id": self.title_id,
            "damage_stats": [dict(d) for d in self.damage_stats],
            "is_demo": self.is_demo,
            "summary": self.compute_summary(),
            "rounds": [r.to_dict() for r in ordered],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> MatchRecord:
        rounds = [RoundRecord.from_dict(r) for r in (data.get("rounds") or [])]
        return cls(
            match_id=str(data["match_id"]),
            started_at=str(data["started_at"]),
            ended_at=data.get("ended_at"),
            mode=str(data.get("mode", "coop")),
            difficulty=str(data.get("difficulty", "常规模拟")),
            strategy=str(data.get("strategy", "")),
            strategy_initiator=str(data.get("strategy_initiator", "")),
            duration_sec=int(data.get("duration_sec", 0)),
            can_carry_gold=bool(data.get("can_carry_gold", False)),
            opening_covenants=[str(x) for x in (data.get("opening_covenants") or [])],
            banned_operators=[str(x) for x in (data.get("banned_operators") or [])],
            banned_core_covenants=[
                str(x) for x in (data.get("banned_core_covenants") or [])
            ],
            banned_extra_covenants=[
                str(x) for x in (data.get("banned_extra_covenants") or [])
            ],
            boss_name=str(data.get("boss_name", "")),
            secret_boss_name=str(data.get("secret_boss_name", "")),
            skland_total_gold_spent=(
                int(data["skland_total_gold_spent"])
                if data.get("skland_total_gold_spent") is not None
                else None
            ),
            kill_count=(
                int(data["kill_count"]) if data.get("kill_count") is not None else None
            ),
            normal_enemy_total=(
                int(data["normal_enemy_total"])
                if data.get("normal_enemy_total") is not None
                else None
            ),
            result=str(data.get("result", "unknown")),
            final_round=int(data.get("final_round", 0)),
            primary_covenant=str(data.get("primary_covenant", "")),
            skland_synced=bool(data.get("skland_synced", False)),
            final_covenants={
                str(k): int(v) for k, v in (data.get("final_covenants") or {}).items()
            },
            active_non_stack_covenants=[
                str(x) for x in (data.get("active_non_stack_covenants") or [])
            ],
            final_squad=list(data.get("final_squad") or []),
            title_id=str(data.get("title_id") or ""),
            damage_stats=[
                dict(d) for d in (data.get("damage_stats") or []) if isinstance(d, dict)
            ],
            is_demo=bool(data.get("is_demo", False)),
            rounds=rounds,
        )
