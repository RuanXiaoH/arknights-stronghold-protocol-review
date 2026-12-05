"""SQLite storage and demo match seeder for Stronghold Protocol analytics."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from stronghold_stats.models import MatchRecord, RoundRecord

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS matches (
    match_id TEXT PRIMARY KEY,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    mode TEXT NOT NULL DEFAULT 'coop',
    difficulty TEXT NOT NULL DEFAULT '常规模拟',
    strategy TEXT NOT NULL DEFAULT '',
    can_carry_gold INTEGER NOT NULL DEFAULT 0,
    opening_covenants_json TEXT NOT NULL DEFAULT '[]',
    banned_operators_json TEXT NOT NULL DEFAULT '[]',
    result TEXT NOT NULL DEFAULT 'unknown',
    final_round INTEGER NOT NULL DEFAULT 0,
    primary_covenant TEXT NOT NULL DEFAULT '',
    skland_synced INTEGER NOT NULL DEFAULT 0,
    final_covenants_json TEXT NOT NULL DEFAULT '{}',
    final_squad_json TEXT NOT NULL DEFAULT '[]',
    is_demo INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS rounds (
    match_id TEXT NOT NULL,
    round_num INTEGER NOT NULL,
    shop_tier INTEGER NOT NULL DEFAULT 1,
    upgraded_to_tier INTEGER,
    leaked_count INTEGER NOT NULL DEFAULT 0,
    covered_count INTEGER NOT NULL DEFAULT 0,
    gold_start INTEGER NOT NULL DEFAULT 0,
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
    PRIMARY KEY (match_id, round_num),
    FOREIGN KEY (match_id) REFERENCES matches(match_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_matches_started_at ON matches(started_at DESC);
"""


def _load_cjk_font(size: int) -> Any:
    from PIL import ImageFont

    candidates = [
        Path(r"C:\Windows\Fonts\msyh.ttc"),
        Path(r"C:\Windows\Fonts\msyhbd.ttc"),
        Path(r"C:\Windows\Fonts\simhei.ttf"),
        Path(r"C:\Windows\Fonts\segoeui.ttf"),
    ]
    for font_path in candidates:
        if font_path.exists():
            try:
                return ImageFont.truetype(str(font_path), size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def _render_demo_snapshot(
    out_path: Path,
    match: MatchRecord,
    rnd: RoundRecord,
) -> None:
    """Render a clean tactical schematic WebP snapshot for demo preview mode."""
    from PIL import Image, ImageDraw

    out_path.parent.mkdir(parents=True, exist_ok=True)
    w, h = 960, 540
    img = Image.new("RGB", (w, h), (18, 22, 29))
    draw = ImageDraw.Draw(img)

    title_font = _load_cjk_font(26)
    sub_font = _load_cjk_font(17)
    small_font = _load_cjk_font(14)

    # Top tactical bar
    draw.rectangle([0, 0, w, 64], fill=(27, 33, 44))
    draw.line([0, 64, w, 64], fill=(235, 175, 58), width=2)
    draw.text(
        (24, 16),
        f"DEMO 战前阵型快照  |  第 {rnd.round_num} 回合  ·  {rnd.shop_tier} 本",
        fill=(242, 245, 250),
        font=title_font,
    )
    stack_val = rnd.covenant_stacks.get(match.primary_covenant, 0)
    draw.text(
        (650, 22),
        f"{match.primary_covenant} 层数: {stack_val}",
        fill=(64, 211, 214),
        font=sub_font,
    )

    # Schematic battlefield grid (8 x 5 tiles)
    grid_x, grid_y = 64, 102
    cell_w, cell_h = 84, 62
    for row in range(5):
        for col in range(8):
            x1 = grid_x + col * cell_w
            y1 = grid_y + row * cell_h
            x2 = x1 + cell_w - 6
            y2 = y1 + cell_h - 6
            is_high = row in (0, 4) or (row == 2 and col in (2, 3, 4))
            fill = (38, 49, 64) if is_high else (28, 34, 44)
            outline = (62, 79, 102) if is_high else (46, 56, 70)
            draw.rounded_rectangle([x1, y1, x2, y2], radius=6, fill=fill, outline=outline)

    # Red spawn & Blue protection box
    draw.rounded_rectangle([grid_x, grid_y + 2 * cell_h, grid_x + cell_w - 6, grid_y + 3 * cell_h - 6], radius=6, fill=(138, 40, 46), outline=(235, 92, 92), width=2)
    draw.text((grid_x + 14, grid_y + 2 * cell_h + 18), "出怪口", fill=(255, 232, 232), font=small_font)

    bx = grid_x + 7 * cell_w
    draw.rounded_rectangle([bx, grid_y + 2 * cell_h, bx + cell_w - 6, grid_y + 3 * cell_h - 6], radius=6, fill=(28, 86, 128), outline=(74, 185, 245), width=2)
    draw.text((bx + 14, grid_y + 2 * cell_h + 18), "防线门", fill=(230, 246, 255), font=small_font)

    # Sample deployed operators scaled by round progression
    op_slots = [
        (2, 2, "主C", (235, 175, 58)),
        (3, 1, "盾卫", (74, 185, 245)),
        (4, 2, "叠层", (64, 211, 214)),
        (5, 3, "辅助", (158, 128, 242)),
        (2, 0, "高台", (235, 132, 74)),
        (4, 4, "医疗", (92, 214, 141)),
        (5, 1, "决战", (240, 102, 122)),
    ]
    visible_ops = min(len(op_slots), max(2, (rnd.round_num + 1) // 2))
    for col, row, label, color in op_slots[:visible_ops]:
        cx = grid_x + col * cell_w + 10
        cy = grid_y + row * cell_h + 10
        draw.rounded_rectangle(
            [cx, cy, cx + cell_w - 26, cy + cell_h - 26],
            radius=8,
            fill=(22, 28, 36),
            outline=color,
            width=2,
        )
        draw.text((cx + 10, cy + 10), label, fill=color, font=small_font)

    # Right info sidebar inside schematic
    panel_x = 762
    draw.rounded_rectangle([panel_x, 102, 936, 406], radius=8, fill=(24, 30, 40), outline=(54, 65, 82))
    stats_lines = [
        f"策略: {match.strategy[:8]}",
        f"收入: +{rnd.gold_earned_total}G",
        f"  基础: {rnd.gold_base_earned}G",
        f"  额外: {rnd.gold_extra_earned}G",
        f"升本: -{rnd.gold_upgrade_spent}G",
        f"D牌: {rnd.refresh_count}次 (-{rnd.gold_refresh_spent}G)",
        f"干员: -{rnd.gold_operator_spent}G",
        f"装备: -{rnd.gold_equipment_spent}G",
        f"浪费: {rnd.gold_wasted}G",
        f"漏怪: {rnd.leaked_count}  兜怪: {rnd.covered_count}",
    ]
    for idx, line in enumerate(stats_lines):
        draw.text((panel_x + 14, 118 + idx * 27), line, fill=(210, 220, 232), font=small_font)

    # Bottom footer hint
    draw.rectangle([0, 444, w, h], fill=(22, 27, 36))
    draw.line([0, 444, w, 444], fill=(48, 58, 74), width=1)
    draw.text(
        (24, 464),
        "提示：此处为演示模式生成的阵型示意图；实机接入后将自动保存每回合开战前游戏原画面 WebP 快照。",
        fill=(152, 166, 186),
        font=sub_font,
    )
    draw.text(
        (24, 496),
        f"对局ID: {match.match_id}  |  开局盟约: {' / '.join(match.opening_covenants[:4])}",
        fill=(116, 130, 150),
        font=small_font,
    )

    img.save(out_path, format="WEBP", quality=82)


class MatchDatabase:
    """SQLite database manager for match history and round snapshots."""

    def __init__(self, db_path: Path, snapshots_dir: Path) -> None:
        self.db_path = Path(db_path)
        self.snapshots_dir = Path(snapshots_dir)

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def init_db(self) -> None:
        self.snapshots_dir.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(SCHEMA_SQL)

    def save_match(self, match: MatchRecord) -> None:
        ordered = sorted(match.rounds, key=lambda r: r.round_num)
        final_round = match.final_round or (ordered[-1].round_num if ordered else 0)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO matches (
                    match_id, started_at, ended_at, mode, difficulty, strategy,
                    can_carry_gold, opening_covenants_json, banned_operators_json,
                    result, final_round, primary_covenant, skland_synced,
                    final_covenants_json, final_squad_json, is_demo
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(match_id) DO UPDATE SET
                    started_at=excluded.started_at,
                    ended_at=excluded.ended_at,
                    mode=excluded.mode,
                    difficulty=excluded.difficulty,
                    strategy=excluded.strategy,
                    can_carry_gold=excluded.can_carry_gold,
                    opening_covenants_json=excluded.opening_covenants_json,
                    banned_operators_json=excluded.banned_operators_json,
                    result=excluded.result,
                    final_round=excluded.final_round,
                    primary_covenant=excluded.primary_covenant,
                    skland_synced=excluded.skland_synced,
                    final_covenants_json=excluded.final_covenants_json,
                    final_squad_json=excluded.final_squad_json,
                    is_demo=excluded.is_demo
                """,
                (
                    match.match_id,
                    match.started_at,
                    match.ended_at,
                    match.mode,
                    match.difficulty,
                    match.strategy,
                    int(match.can_carry_gold),
                    json.dumps(match.opening_covenants, ensure_ascii=False),
                    json.dumps(match.banned_operators, ensure_ascii=False),
                    match.result,
                    final_round,
                    match.primary_covenant,
                    int(match.skland_synced),
                    json.dumps(match.final_covenants, ensure_ascii=False),
                    json.dumps(match.final_squad, ensure_ascii=False),
                    int(match.is_demo),
                ),
            )
            conn.execute("DELETE FROM rounds WHERE match_id = ?", (match.match_id,))
            conn.executemany(
                """
                INSERT INTO rounds (
                    match_id, round_num, shop_tier, upgraded_to_tier,
                    leaked_count, covered_count, gold_start,
                    gold_base_earned, gold_extra_earned,
                    gold_upgrade_spent, gold_refresh_spent,
                    gold_operator_spent, gold_equipment_spent, gold_other_purchase_spent,
                    gold_wasted, gold_carry_over,
                    refresh_count, free_refresh_count, paid_refresh_count,
                    covenant_stacks_json, snapshot_path
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        match.match_id,
                        r.round_num,
                        r.shop_tier,
                        r.upgraded_to_tier,
                        r.leaked_count,
                        r.covered_count,
                        r.gold_start,
                        r.gold_base_earned,
                        r.gold_extra_earned,
                        r.gold_upgrade_spent,
                        r.gold_refresh_spent,
                        r.gold_operator_spent,
                        r.gold_equipment_spent,
                        r.gold_other_purchase_spent,
                        r.gold_wasted,
                        r.gold_carry_over,
                        r.refresh_count,
                        r.free_refresh_count,
                        r.paid_refresh_count,
                        json.dumps(r.covenant_stacks, ensure_ascii=False),
                        r.snapshot_path,
                    )
                    for r in ordered
                ],
            )

    def _row_to_match(
        self, row: sqlite3.Row, round_rows: list[sqlite3.Row]
    ) -> MatchRecord:
        rounds = [
            RoundRecord(
                round_num=r["round_num"],
                shop_tier=r["shop_tier"],
                upgraded_to_tier=r["upgraded_to_tier"],
                leaked_count=r["leaked_count"],
                covered_count=r["covered_count"],
                gold_start=r["gold_start"],
                gold_base_earned=r["gold_base_earned"],
                gold_extra_earned=r["gold_extra_earned"],
                gold_upgrade_spent=r["gold_upgrade_spent"],
                gold_refresh_spent=r["gold_refresh_spent"],
                gold_operator_spent=r["gold_operator_spent"],
                gold_equipment_spent=r["gold_equipment_spent"],
                gold_other_purchase_spent=r["gold_other_purchase_spent"],
                gold_wasted=r["gold_wasted"],
                gold_carry_over=r["gold_carry_over"],
                refresh_count=r["refresh_count"],
                free_refresh_count=r["free_refresh_count"],
                paid_refresh_count=r["paid_refresh_count"],
                covenant_stacks=json.loads(r["covenant_stacks_json"] or "{}"),
                snapshot_path=r["snapshot_path"],
            )
            for r in round_rows
        ]
        return MatchRecord(
            match_id=row["match_id"],
            started_at=row["started_at"],
            ended_at=row["ended_at"],
            mode=row["mode"],
            difficulty=row["difficulty"],
            strategy=row["strategy"],
            can_carry_gold=bool(row["can_carry_gold"]),
            opening_covenants=json.loads(row["opening_covenants_json"] or "[]"),
            banned_operators=json.loads(row["banned_operators_json"] or "[]"),
            result=row["result"],
            final_round=row["final_round"],
            primary_covenant=row["primary_covenant"],
            skland_synced=bool(row["skland_synced"]),
            final_covenants=json.loads(row["final_covenants_json"] or "{}"),
            final_squad=json.loads(row["final_squad_json"] or "[]"),
            is_demo=bool(row["is_demo"]),
            rounds=rounds,
        )

    def get_match(self, match_id: str) -> MatchRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM matches WHERE match_id = ?", (match_id,)
            ).fetchone()
            if row is None:
                return None
            round_rows = conn.execute(
                "SELECT * FROM rounds WHERE match_id = ? ORDER BY round_num ASC",
                (match_id,),
            ).fetchall()
            return self._row_to_match(row, round_rows)

    def list_matches(
        self,
        include_demo: bool = True,
        strategy: str | None = None,
        mode: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if not include_demo:
            clauses.append("is_demo = 0")
        if strategy:
            clauses.append("strategy LIKE ?")
            params.append(f"%{strategy}%")
        if mode in ("coop", "solo"):
            clauses.append("mode = ?")
            params.append(mode)

        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT match_id FROM matches {where} ORDER BY started_at DESC",
                params,
            ).fetchall()

        items: list[dict[str, Any]] = []
        for row in rows:
            match = self.get_match(row["match_id"])
            if match is None:
                continue
            summary = match.compute_summary()
            items.append(
                {
                    "match_id": match.match_id,
                    "started_at": match.started_at,
                    "ended_at": match.ended_at,
                    "mode": match.mode,
                    "difficulty": match.difficulty,
                    "strategy": match.strategy,
                    "result": match.result,
                    "final_round": match.final_round,
                    "primary_covenant": match.primary_covenant,
                    "skland_synced": match.skland_synced,
                    "is_demo": match.is_demo,
                    "summary": summary,
                }
            )
        return items

    def delete_match(self, match_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM matches WHERE match_id = ?", (match_id,))
            return cur.rowcount > 0

    def ensure_demo_data(self) -> None:
        """Idempotently seed 2 realistic demo matches + WebP snapshots."""
        self.init_db()
        demos = self._build_demo_matches()
        for match in demos:
            if self.get_match(match.match_id) is None:
                self.save_match(match)
            for rnd in match.rounds:
                if rnd.snapshot_path:
                    snap_file = self.snapshots_dir / rnd.snapshot_path
                    if not snap_file.exists():
                        _render_demo_snapshot(snap_file, match, rnd)

    def _build_demo_matches(self) -> list[MatchRecord]:
        # Match 1: 14-round co-op victory (normal no-carry strategy)
        # Tuple fields:
        # (r, tier, up_to, leak, cover, base, extra, up_g, ref_g, op_g, eq_g, oth_g, waste, ref_free, ref_paid, stack_main, stack_sub)
        coop_rows = [
            (1, 1, None, 0, 0, 5, 0, 0, 0, 4, 0, 0, 1, 0, 0, 0, 0),
            (2, 2, 2, 0, 0, 6, 1, 4, 0, 3, 0, 0, 0, 0, 0, 3, 0),
            (3, 2, None, 0, 0, 7, 2, 0, 1, 6, 2, 0, 0, 1, 1, 6, 2),
            (4, 3, 3, 2, 0, 8, 2, 5, 1, 4, 0, 0, 0, 1, 1, 10, 3),
            (5, 3, None, 0, 3, 9, 4, 0, 2, 7, 3, 0, 1, 1, 2, 16, 4),
            (6, 4, 4, 3, 0, 10, 3, 7, 1, 5, 0, 0, 0, 0, 1, 22, 6),
            (7, 4, None, 0, 4, 11, 5, 0, 3, 8, 4, 0, 1, 1, 3, 31, 8),
            (8, 4, None, 1, 0, 12, 6, 0, 4, 9, 5, 0, 0, 1, 4, 42, 10),
            (9, 5, 5, 0, 5, 13, 8, 9, 2, 6, 4, 0, 0, 1, 2, 54, 12),
            (10, 5, None, 0, 6, 14, 10, 0, 5, 11, 7, 0, 1, 1, 5, 68, 14),
            (11, 5, None, 0, 8, 14, 12, 0, 6, 12, 8, 0, 0, 1, 6, 82, 16),
            (12, 6, 6, 0, 5, 15, 14, 11, 4, 9, 5, 0, 0, 1, 4, 95, 18),
            (13, 6, None, 0, 7, 15, 16, 0, 7, 13, 9, 2, 0, 1, 7, 108, 20),
            (14, 6, None, 0, 4, 16, 18, 0, 8, 12, 11, 2, 1, 1, 8, 120, 22),
        ]
        coop_rounds = [
            RoundRecord(
                round_num=r,
                shop_tier=tier,
                upgraded_to_tier=up_to,
                leaked_count=leak,
                covered_count=cover,
                gold_start=0,
                gold_base_earned=base,
                gold_extra_earned=extra,
                gold_upgrade_spent=up_g,
                gold_refresh_spent=ref_g,
                gold_operator_spent=op_g,
                gold_equipment_spent=eq_g,
                gold_other_purchase_spent=oth_g,
                gold_wasted=waste,
                gold_carry_over=0,
                refresh_count=ref_free + ref_paid,
                free_refresh_count=ref_free,
                paid_refresh_count=ref_paid,
                covenant_stacks={"谢拉格": s_main, "灵巧": s_sub},
                snapshot_path=f"demo_coop_001/r{r:02d}.webp",
            )
            for (
                r,
                tier,
                up_to,
                leak,
                cover,
                base,
                extra,
                up_g,
                ref_g,
                op_g,
                eq_g,
                oth_g,
                waste,
                ref_free,
                ref_paid,
                s_main,
                s_sub,
            ) in coop_rows
        ]
        demo_coop = MatchRecord(
            match_id="demo_coop_001",
            started_at="2026-12-05 16:10:00",
            ended_at="2026-12-05 16:44:20",
            mode="coop",
            difficulty="绝境模拟",
            strategy="耶拉（谢拉格）",
            can_carry_gold=False,
            opening_covenants=["谢拉格", "叙拉古", "维多利亚", "灵巧", "精准", "奥术"],
            banned_operators=["维什戴尔", "玛恩纳", "林", "澄闪", "艾雅法拉", "史尔特尔"],
            result="win",
            final_round=14,
            primary_covenant="谢拉格",
            skland_synced=True,
            final_covenants={"谢拉格": 120, "灵巧": 22, "精准": 6},
            final_squad=[
                {"name": "灵知", "tier": 5, "elite": True},
                {"name": "银灰", "tier": 6, "elite": True},
                {"name": "锏", "tier": 6, "elite": True},
                {"name": "初雪", "tier": 4, "elite": True},
                {"name": "角峰", "tier": 3, "elite": True},
                {"name": "伊内丝", "tier": 5, "elite": False},
            ],
            is_demo=True,
            rounds=coop_rounds,
        )

        # Match 2: 10-round solo loss with carry-over gold strategy
        # (r, tier, up_to, leak, base, extra, up_g, ref_g, op_g, eq_g, carry_out, ref_free, ref_paid, stack_main)
        solo_rows = [
            (1, 1, None, 0, 5, 0, 0, 0, 3, 0, 2, 0, 0, 0),
            (2, 2, 2, 0, 6, 0, 4, 0, 3, 0, 1, 0, 0, 2),
            (3, 2, None, 0, 7, 1, 0, 1, 5, 0, 3, 1, 1, 5),
            (4, 3, 3, 1, 8, 2, 5, 1, 4, 2, 1, 0, 1, 8),
            (5, 3, None, 2, 9, 2, 0, 3, 6, 2, 1, 1, 3, 12),
            (6, 4, 4, 4, 10, 3, 7, 2, 4, 0, 1, 0, 2, 16),
            (7, 4, None, 3, 11, 2, 0, 4, 6, 3, 1, 1, 4, 21),
            (8, 4, None, 2, 12, 4, 0, 5, 8, 3, 1, 1, 5, 27),
            (9, 5, 5, 5, 13, 3, 9, 3, 5, 0, 0, 0, 3, 32),
            (10, 5, None, 7, 14, 5, 0, 7, 7, 5, 0, 1, 7, 36),
        ]
        solo_rounds: list[RoundRecord] = []
        prev_carry = 0
        for (
            r,
            tier,
            up_to,
            leak,
            base,
            extra,
            up_g,
            ref_g,
            op_g,
            eq_g,
            carry_out,
            ref_free,
            ref_paid,
            s_main,
        ) in solo_rows:
            solo_rounds.append(
                RoundRecord(
                    round_num=r,
                    shop_tier=tier,
                    upgraded_to_tier=up_to,
                    leaked_count=leak,
                    covered_count=0,
                    gold_start=prev_carry,
                    gold_base_earned=base,
                    gold_extra_earned=extra,
                    gold_upgrade_spent=up_g,
                    gold_refresh_spent=ref_g,
                    gold_operator_spent=op_g,
                    gold_equipment_spent=eq_g,
                    gold_other_purchase_spent=0,
                    gold_wasted=0,
                    gold_carry_over=carry_out,
                    refresh_count=ref_free + ref_paid,
                    free_refresh_count=ref_free,
                    paid_refresh_count=ref_paid,
                    covenant_stacks={"维多利亚": s_main, "奥术": max(0, r - 3)},
                    snapshot_path=f"demo_solo_002/r{r:02d}.webp",
                )
            )
            prev_carry = carry_out

        demo_solo = MatchRecord(
            match_id="demo_solo_002",
            started_at="2026-12-05 14:25:00",
            ended_at="2026-12-05 14:49:10",
            mode="solo",
            difficulty="险境模拟",
            strategy="坎诺特（存钱策略）",
            can_carry_gold=True,
            opening_covenants=["维多利亚", "炎", "卡西米尔", "奥术", "独行"],
            banned_operators=["号角", "伊内丝", "逻各斯", "提丰"],
            result="loss",
            final_round=10,
            primary_covenant="维多利亚",
            skland_synced=False,
            final_covenants={"维多利亚": 36, "奥术": 7},
            final_squad=[
                {"name": "风笛", "tier": 5, "elite": True},
                {"name": "琴柳", "tier": 4, "elite": True},
                {"name": "推进之王", "tier": 5, "elite": False},
            ],
            is_demo=True,
            rounds=solo_rounds,
        )
        return [demo_coop, demo_solo]
