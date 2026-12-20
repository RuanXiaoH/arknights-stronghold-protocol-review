"""SQLite storage and demo match seeder for Stronghold Protocol analytics."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from stronghold_stats.models import NON_STACKING_COVENANTS, MatchRecord, RoundRecord
from stronghold_stats.storage.capture_fields import apply_capture_fields
from stronghold_stats.storage.capture_overview import capture_overview, operator_grab_rates

MIN_OPERATOR_PICKS = 3

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS matches (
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
    normal_enemy_total INTEGER,
    result TEXT NOT NULL DEFAULT 'unknown',
    final_round INTEGER NOT NULL DEFAULT 0,
    primary_covenant TEXT NOT NULL DEFAULT '',
    skland_synced INTEGER NOT NULL DEFAULT 0,
    final_covenants_json TEXT NOT NULL DEFAULT '{}',
    active_non_stack_covenants_json TEXT NOT NULL DEFAULT '[]',
    final_squad_json TEXT NOT NULL DEFAULT '[]',
    title_id TEXT NOT NULL DEFAULT '',
    damage_stats_json TEXT NOT NULL DEFAULT '[]',
    is_demo INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS skland_career (
    season_id TEXT PRIMARY KEY,
    updated_at TEXT NOT NULL,
    player_name TEXT NOT NULL DEFAULT '',
    player_level INTEGER NOT NULL DEFAULT 0,
    avatar_url TEXT NOT NULL DEFAULT '',
    max_mode TEXT NOT NULL DEFAULT '',
    total_trophy INTEGER NOT NULL DEFAULT 0,
    total_be_like INTEGER NOT NULL DEFAULT 0,
    multi_total INTEGER NOT NULL DEFAULT 0,
    multi_win INTEGER NOT NULL DEFAULT 0,
    multi_hard_win INTEGER NOT NULL DEFAULT 0,
    single_total INTEGER NOT NULL DEFAULT 0,
    single_win INTEGER NOT NULL DEFAULT 0,
    single_hard_win INTEGER NOT NULL DEFAULT 0,
    top_bonds_json TEXT NOT NULL DEFAULT '[]',
    top_strategies_json TEXT NOT NULL DEFAULT '[]',
    band_badges_json TEXT NOT NULL DEFAULT '[]',
    title_type_cnt_json TEXT NOT NULL DEFAULT '{}',
    normal_titles_json TEXT NOT NULL DEFAULT '[]',
    special_titles_json TEXT NOT NULL DEFAULT '[]',
    raw_json TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS rounds (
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
            self._migrate_schema(conn)

    @staticmethod
    def _migrate_schema(conn: sqlite3.Connection) -> None:
        match_cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(matches)").fetchall()
        }
        match_additions = [
            ("network_report", "TEXT"),
            ("strategy_initiator", "TEXT NOT NULL DEFAULT ''"),
            ("duration_sec", "INTEGER NOT NULL DEFAULT 0"),
            ("banned_core_covenants_json", "TEXT NOT NULL DEFAULT '[]'"),
            ("banned_extra_covenants_json", "TEXT NOT NULL DEFAULT '[]'"),
            ("boss_name", "TEXT NOT NULL DEFAULT ''"),
            ("secret_boss_name", "TEXT NOT NULL DEFAULT ''"),
            ("skland_total_gold_spent", "INTEGER"),
            ("kill_count", "INTEGER"),
            ("normal_enemy_total", "INTEGER"),
            ("active_non_stack_covenants_json", "TEXT NOT NULL DEFAULT '[]'"),
            ("title_id", "TEXT NOT NULL DEFAULT ''"),
            ("damage_stats_json", "TEXT NOT NULL DEFAULT '[]'"),
        ]
        for col, ddl in match_additions:
            if col not in match_cols:
                conn.execute(f"ALTER TABLE matches ADD COLUMN {col} {ddl}")

        round_cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(rounds)").fetchall()
        }
        if "starting_gold" not in round_cols:
            conn.execute(
                "ALTER TABLE rounds ADD COLUMN starting_gold INTEGER NOT NULL DEFAULT 0"
            )

    def save_network_report(self, match: MatchRecord, report: dict) -> None:
        with self._connect() as conn:
            conn.execute("""
                INSERT INTO matches (match_id, started_at, ended_at, mode, difficulty,
                                     duration_sec, final_round, result, network_report,
                                     damage_stats_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(match_id) DO UPDATE SET network_report=excluded.network_report,
                    damage_stats_json=CASE WHEN excluded.damage_stats_json != '[]'
                        THEN excluded.damage_stats_json ELSE matches.damage_stats_json END
            """, (match.match_id, match.started_at, match.ended_at, match.mode, match.difficulty,
                  match.duration_sec, match.final_round, match.result, json.dumps(report),
                  json.dumps(match.damage_stats, ensure_ascii=False)))

    def network_reports(self, match_ids: set[str]) -> dict[str, dict]:
        """Captured reports for the given matches (matches without one are left out)."""
        if not match_ids:
            return {}
        with self._connect() as conn:
            names = {r["name"] for r in conn.execute("PRAGMA table_info(matches)")}
            if "network_report" not in names:
                return {}
            rows = conn.execute(
                "SELECT match_id, network_report FROM matches WHERE network_report IS NOT NULL"
            ).fetchall()
        out = {}
        for row in rows:
            if row["match_id"] in match_ids:
                try:
                    out[row["match_id"]] = json.loads(row["network_report"])
                except (TypeError, ValueError):
                    continue
        return out

    def network_report(self, match_id: str):
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM matches WHERE match_id=?", (match_id,)).fetchone()
        raw = dict(row).get("network_report") if row else None
        return json.loads(raw) if raw else None

    def save_match(self, match: MatchRecord) -> None:
        ordered = sorted(match.rounds, key=lambda r: r.round_num)
        final_round = match.final_round or (ordered[-1].round_num if ordered else 0)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO matches (
                    match_id, started_at, ended_at, mode, difficulty, strategy,
                    strategy_initiator, duration_sec,
                    can_carry_gold, opening_covenants_json, banned_operators_json,
                    banned_core_covenants_json, banned_extra_covenants_json,
                    boss_name, secret_boss_name, skland_total_gold_spent, kill_count,
                    normal_enemy_total,
                    result, final_round, primary_covenant, skland_synced,
                    final_covenants_json, active_non_stack_covenants_json,
                    final_squad_json, title_id, damage_stats_json, is_demo
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(match_id) DO UPDATE SET
                    started_at=excluded.started_at,
                    ended_at=excluded.ended_at,
                    mode=excluded.mode,
                    difficulty=excluded.difficulty,
                    strategy=excluded.strategy,
                    strategy_initiator=excluded.strategy_initiator,
                    duration_sec=excluded.duration_sec,
                    can_carry_gold=excluded.can_carry_gold,
                    opening_covenants_json=excluded.opening_covenants_json,
                    banned_operators_json=excluded.banned_operators_json,
                    banned_core_covenants_json=excluded.banned_core_covenants_json,
                    banned_extra_covenants_json=excluded.banned_extra_covenants_json,
                    boss_name=excluded.boss_name,
                    secret_boss_name=excluded.secret_boss_name,
                    skland_total_gold_spent=excluded.skland_total_gold_spent,
                    kill_count=excluded.kill_count,
                    normal_enemy_total=excluded.normal_enemy_total,
                    result=excluded.result,
                    final_round=excluded.final_round,
                    primary_covenant=excluded.primary_covenant,
                    skland_synced=excluded.skland_synced,
                    final_covenants_json=excluded.final_covenants_json,
                    active_non_stack_covenants_json=excluded.active_non_stack_covenants_json,
                    final_squad_json=excluded.final_squad_json,
                    title_id=excluded.title_id,
                    damage_stats_json=excluded.damage_stats_json,
                    is_demo=excluded.is_demo
                """,
                (
                    match.match_id,
                    match.started_at,
                    match.ended_at,
                    match.mode,
                    match.difficulty,
                    match.strategy,
                    match.strategy_initiator,
                    int(match.duration_sec or 0),
                    int(match.can_carry_gold),
                    json.dumps(match.opening_covenants, ensure_ascii=False),
                    json.dumps(match.banned_operators, ensure_ascii=False),
                    json.dumps(match.banned_core_covenants, ensure_ascii=False),
                    json.dumps(match.banned_extra_covenants, ensure_ascii=False),
                    match.boss_name,
                    match.secret_boss_name,
                    match.skland_total_gold_spent,
                    match.kill_count,
                    match.normal_enemy_total,
                    match.result,
                    final_round,
                    match.primary_covenant,
                    int(match.skland_synced),
                    json.dumps(match.final_covenants, ensure_ascii=False),
                    json.dumps(match.active_non_stack_covenants, ensure_ascii=False),
                    json.dumps(match.final_squad, ensure_ascii=False),
                    str(match.title_id or ""),
                    json.dumps(match.damage_stats, ensure_ascii=False),
                    int(match.is_demo),
                ),
            )
            conn.execute("DELETE FROM rounds WHERE match_id = ?", (match.match_id,))
            conn.executemany(
                """
                INSERT INTO rounds (
                    match_id, round_num, shop_tier, upgraded_to_tier,
                    leaked_count, covered_count, gold_start, starting_gold,
                    gold_base_earned, gold_extra_earned,
                    gold_upgrade_spent, gold_refresh_spent,
                    gold_operator_spent, gold_equipment_spent, gold_other_purchase_spent,
                    gold_wasted, gold_carry_over,
                    refresh_count, free_refresh_count, paid_refresh_count,
                    covenant_stacks_json, snapshot_path
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                        r.starting_gold or r.gold_base_earned,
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
        self, row: sqlite3.Row, round_rows: list[sqlite3.Row], *, prefer_capture: bool = True
    ) -> MatchRecord:
        rounds = [
            RoundRecord(
                round_num=r["round_num"],
                shop_tier=r["shop_tier"],
                upgraded_to_tier=r["upgraded_to_tier"],
                leaked_count=r["leaked_count"],
                covered_count=r["covered_count"],
                gold_start=r["gold_start"],
                starting_gold=r["starting_gold"],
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
        row_keys = set(row.keys())
        match = MatchRecord(
            match_id=row["match_id"],
            started_at=row["started_at"],
            ended_at=row["ended_at"],
            mode=row["mode"],
            difficulty=row["difficulty"],
            strategy=row["strategy"],
            strategy_initiator=row["strategy_initiator"] or "",
            duration_sec=int(row["duration_sec"] or 0),
            can_carry_gold=bool(row["can_carry_gold"]),
            opening_covenants=json.loads(row["opening_covenants_json"] or "[]"),
            banned_operators=json.loads(row["banned_operators_json"] or "[]"),
            banned_core_covenants=json.loads(
                row["banned_core_covenants_json"] or "[]"
            ),
            banned_extra_covenants=json.loads(
                row["banned_extra_covenants_json"] or "[]"
            ),
            boss_name=row["boss_name"] or "",
            secret_boss_name=row["secret_boss_name"] or "",
            skland_total_gold_spent=row["skland_total_gold_spent"],
            kill_count=row["kill_count"],
            normal_enemy_total=(
                row["normal_enemy_total"] if "normal_enemy_total" in row_keys else None
            ),
            result=row["result"],
            final_round=row["final_round"],
            primary_covenant=row["primary_covenant"],
            skland_synced=bool(row["skland_synced"]),
            final_covenants=json.loads(row["final_covenants_json"] or "{}"),
            active_non_stack_covenants=json.loads(
                row["active_non_stack_covenants_json"] or "[]"
            ),
            final_squad=json.loads(row["final_squad_json"] or "[]"),
            title_id=(row["title_id"] or "") if "title_id" in row_keys else "",
            damage_stats=(
                json.loads(row["damage_stats_json"] or "[]")
                if "damage_stats_json" in row_keys
                else []
            ),
            is_demo=bool(row["is_demo"]),
            rounds=rounds,
        )
        raw_report = row["network_report"] if prefer_capture and "network_report" in row_keys else None
        if raw_report:
            try:
                report = json.loads(raw_report)
            except ValueError:
                report = None
            if isinstance(report, dict):
                apply_capture_fields(match, report)
        return match

    def save_career(self, career: dict[str, Any]) -> None:
        """Upsert a Skland season career overview snapshot."""
        season_id = str(career.get("season_id") or "default").strip() or "default"
        updated_at = str(career.get("updated_at") or "")
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO skland_career (
                    season_id, updated_at, player_name, player_level, avatar_url,
                    max_mode, total_trophy, total_be_like,
                    multi_total, multi_win, multi_hard_win,
                    single_total, single_win, single_hard_win,
                    top_bonds_json, top_strategies_json, band_badges_json,
                    title_type_cnt_json, normal_titles_json, special_titles_json,
                    raw_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(season_id) DO UPDATE SET
                    updated_at=excluded.updated_at,
                    player_name=excluded.player_name,
                    player_level=excluded.player_level,
                    avatar_url=excluded.avatar_url,
                    max_mode=excluded.max_mode,
                    total_trophy=excluded.total_trophy,
                    total_be_like=excluded.total_be_like,
                    multi_total=excluded.multi_total,
                    multi_win=excluded.multi_win,
                    multi_hard_win=excluded.multi_hard_win,
                    single_total=excluded.single_total,
                    single_win=excluded.single_win,
                    single_hard_win=excluded.single_hard_win,
                    top_bonds_json=excluded.top_bonds_json,
                    top_strategies_json=excluded.top_strategies_json,
                    band_badges_json=excluded.band_badges_json,
                    title_type_cnt_json=excluded.title_type_cnt_json,
                    normal_titles_json=excluded.normal_titles_json,
                    special_titles_json=excluded.special_titles_json,
                    raw_json=excluded.raw_json
                """,
                (
                    season_id,
                    updated_at,
                    str(career.get("player_name") or ""),
                    int(career.get("player_level") or 0),
                    str(career.get("avatar_url") or ""),
                    str(career.get("max_mode") or ""),
                    int(career.get("total_trophy") or 0),
                    int(career.get("total_be_like") or 0),
                    int(career.get("multi_total") or 0),
                    int(career.get("multi_win") or 0),
                    int(career.get("multi_hard_win") or 0),
                    int(career.get("single_total") or 0),
                    int(career.get("single_win") or 0),
                    int(career.get("single_hard_win") or 0),
                    json.dumps(career.get("top_bonds") or [], ensure_ascii=False),
                    json.dumps(career.get("top_strategies") or [], ensure_ascii=False),
                    json.dumps(career.get("band_badges") or [], ensure_ascii=False),
                    json.dumps(career.get("title_type_cnt") or {}, ensure_ascii=False),
                    json.dumps(career.get("normal_titles") or [], ensure_ascii=False),
                    json.dumps(career.get("special_titles") or [], ensure_ascii=False),
                    json.dumps(career.get("raw") or {}, ensure_ascii=False),
                ),
            )

    def get_career(self, season_id: str = "") -> dict[str, Any] | None:
        """Fetch a saved Skland career snapshot (latest updated if season_id is empty)."""
        with self._connect() as conn:
            if season_id:
                row = conn.execute(
                    "SELECT * FROM skland_career WHERE season_id = ?", (season_id,)
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM skland_career ORDER BY updated_at DESC LIMIT 1"
                ).fetchone()
        if row is None:
            return None
        multi_total = int(row["multi_total"] or 0)
        multi_win = int(row["multi_win"] or 0)
        single_total = int(row["single_total"] or 0)
        single_win = int(row["single_win"] or 0)
        return {
            "season_id": row["season_id"],
            "updated_at": row["updated_at"],
            "player_name": row["player_name"],
            "player_level": int(row["player_level"] or 0),
            "avatar_url": row["avatar_url"],
            "max_mode": row["max_mode"],
            "total_trophy": int(row["total_trophy"] or 0),
            "total_be_like": int(row["total_be_like"] or 0),
            "multi_total": multi_total,
            "multi_win": multi_win,
            "multi_hard_win": int(row["multi_hard_win"] or 0),
            "multi_win_rate": round(multi_win / multi_total, 4) if multi_total else 0.0,
            "single_total": single_total,
            "single_win": single_win,
            "single_hard_win": int(row["single_hard_win"] or 0),
            "single_win_rate": round(single_win / single_total, 4) if single_total else 0.0,
            "top_bonds": json.loads(row["top_bonds_json"] or "[]"),
            "top_strategies": json.loads(row["top_strategies_json"] or "[]"),
            "band_badges": json.loads(row["band_badges_json"] or "[]"),
            "title_type_cnt": json.loads(row["title_type_cnt_json"] or "{}"),
            "normal_titles": json.loads(row["normal_titles_json"] or "[]"),
            "special_titles": json.loads(row["special_titles_json"] or "[]"),
            "raw": json.loads(row["raw_json"] or "{}"),
        }

    def get_match(self, match_id: str, *, prefer_capture: bool = True) -> MatchRecord | None:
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
            return self._row_to_match(row, round_rows, prefer_capture=prefer_capture)

    def _load_matches_bulk(
        self,
        *,
        include_demo: bool = True,
        strategy: str | None = None,
        mode: str | None = None,
        difficulty: str | None = None,
        result: str | None = None,
    ) -> list[MatchRecord]:
        """Load matching MatchRecord rows + rounds in one connection (2 queries)."""
        clauses: list[str] = []
        params: list[Any] = []
        if not include_demo:
            clauses.append("is_demo = 0")
        if strategy:
            clauses.append("(strategy LIKE ? OR strategy_initiator LIKE ?)")
            like_val = f"%{strategy}%"
            params.extend([like_val, like_val])
        if difficulty:
            clauses.append("difficulty = ?")
            params.append(difficulty)

        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._connect() as conn:
            match_rows = conn.execute(
                f"SELECT * FROM matches {where} ORDER BY started_at DESC",
                params,
            ).fetchall()
            if not match_rows:
                return []
            match_ids = [r["match_id"] for r in match_rows]
            placeholders = ",".join("?" for _ in match_ids)
            round_rows = conn.execute(
                f"SELECT * FROM rounds WHERE match_id IN ({placeholders}) ORDER BY round_num ASC",
                match_ids,
            ).fetchall()

        rounds_by_match: dict[str, list[sqlite3.Row]] = {}
        for rrow in round_rows:
            rounds_by_match.setdefault(rrow["match_id"], []).append(rrow)

        matches = [
            self._row_to_match(mrow, rounds_by_match.get(mrow["match_id"], []))
            for mrow in match_rows
        ]
        return sorted(
            (m for m in matches
             if (mode not in ("coop", "solo") or m.mode == mode)
             and (result not in ("win", "loss", "unknown") or m.result == result)),
            key=lambda m: m.started_at, reverse=True,
        )

    def list_matches(
        self,
        include_demo: bool = True,
        strategy: str | None = None,
        mode: str | None = None,
        difficulty: str | None = None,
        result: str | None = None,
        has_rounds_only: bool = False,
    ) -> list[dict[str, Any]]:
        matches = self._load_matches_bulk(
            include_demo=include_demo,
            strategy=strategy,
            mode=mode,
            difficulty=difficulty,
            result=result,
        )
        items: list[dict[str, Any]] = []
        with self._connect() as conn:
            captured = set()
            if any(r["name"] == "network_report" for r in conn.execute("PRAGMA table_info(matches)")):
                captured = {r[0] for r in conn.execute("SELECT match_id FROM matches WHERE network_report IS NOT NULL")}
        for match in matches:
            if has_rounds_only and not match.rounds and match.match_id not in captured:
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
                    "strategy_initiator": match.strategy_initiator,
                    "duration_sec": match.duration_sec,
                    "boss_name": match.boss_name,
                    "secret_boss_name": match.secret_boss_name,
                    "skland_total_gold_spent": match.skland_total_gold_spent,
                    "total_gold_spent": match.total_gold_spent,
                    "kill_count": match.kill_count,
                    "result": match.result,
                    "final_round": match.final_round,
                    "primary_covenant": match.primary_covenant,
                    "skland_synced": match.skland_synced,
                    "is_demo": match.is_demo,
                    "has_network": match.match_id in captured,
                    "has_local_rounds": bool(match.rounds) or match.match_id in captured,
                    "has_snapshots": any(bool(r.snapshot_path) for r in match.rounds),
                    "squad_count": len(match.final_squad),
                    "title_id": match.title_id,
                    "active_non_stack_covenants": list(match.active_non_stack_covenants),
                    "summary": summary,
                }
            )
        return items

    def compute_overview_stats(
        self,
        *,
        include_demo: bool = False,
        mode: str | None = None,
        difficulty: str | None = None,
        strategy: str | None = None,
    ) -> dict[str, Any]:
        """Aggregate career/history statistics across stored matches for the Overview view."""
        base_matches = self._load_matches_bulk(include_demo=include_demo)
        filter_difficulties = sorted({m.difficulty for m in base_matches if m.difficulty})
        filter_strategies = sorted({m.strategy for m in base_matches if m.strategy})

        mode_filter = mode if mode in ("coop", "solo") else None
        diff_filter = (difficulty or "").strip() or None
        strat_filter = (strategy or "").strip() or None

        filtered: list[MatchRecord] = []
        for m in base_matches:
            if mode_filter and m.mode != mode_filter:
                continue
            if diff_filter and m.difficulty != diff_filter:
                continue
            if strat_filter and (
                strat_filter not in (m.strategy or "")
                and strat_filter not in (m.strategy_initiator or "")
            ):
                continue
            filtered.append(m)

        def _rate(num: int, den: int) -> float:
            return round(num / den, 4) if den > 0 else 0.0

        def _avg(vals: list[int | float]) -> float:
            return round(sum(vals) / len(vals), 2) if vals else 0.0

        def _avg_or_none(vals: list[int | float]) -> float | None:
            return round(sum(vals) / len(vals), 2) if vals else None

        total_matches = len(filtered)
        wins = sum(1 for m in filtered if m.result == "win")
        losses = sum(1 for m in filtered if m.result == "loss")
        coop_list = [m for m in filtered if m.mode == "coop"]
        solo_list = [m for m in filtered if m.mode == "solo"]
        coop_wins = sum(1 for m in coop_list if m.result == "win")
        solo_wins = sum(1 for m in solo_list if m.result == "win")

        dur_vals = [m.duration_sec for m in filtered if m.duration_sec > 0]
        rnd_vals = [m.final_round for m in filtered if m.final_round > 0]
        gold_vals = [
            m.total_gold_spent
            for m in filtered
            if m.total_gold_spent is not None
        ]
        kill_vals = [m.kill_count for m in filtered if m.kill_count is not None]

        max_stack_info: dict[str, Any] = {"covenant": "", "stack": 0, "match_id": ""}
        boss_kill_matches = 0
        secret_boss_kills = 0

        round_dist_buckets: dict[int, dict[str, int]] = {}
        tier_win_samples = 0
        tier_loss_samples = 0
        win_curve_buckets: dict[int, list[int]] = {}
        loss_curve_buckets: dict[int, list[int]] = {}
        win_reach_buckets: dict[int, list[int]] = {t: [] for t in range(2, 7)}
        loss_reach_buckets: dict[int, list[int]] = {t: [] for t in range(2, 7)}

        diff_buckets: dict[tuple[str, str], dict[str, Any]] = {}
        strat_buckets: dict[str, dict[str, Any]] = {}
        prim_cov_buckets: dict[str, dict[str, Any]] = {}
        cov_appear_buckets: dict[str, dict[str, Any]] = {}
        non_stack_counts: dict[str, int] = {}
        covenant_matches = 0
        boss_buckets: dict[str, dict[str, int]] = {}
        op_buckets: dict[str, dict[str, Any]] = {}

        for m in filtered:
            is_win = m.result == "win"
            is_loss = m.result == "loss"

            # Best single-match covenant stack
            for cov_name, stk in (m.final_covenants or {}).items():
                if stk > max_stack_info["stack"]:
                    max_stack_info = {
                        "covenant": cov_name,
                        "stack": int(stk),
                        "match_id": m.match_id,
                    }

            # Difficulty breakdown
            dkey = (m.mode, m.difficulty or "未知")
            dbk = diff_buckets.setdefault(
                dkey,
                {
                    "mode": m.mode,
                    "difficulty": m.difficulty or "未知",
                    "total": 0,
                    "wins": 0,
                    "losses": 0,
                    "rounds": [],
                    "golds": [],
                    "kills": [],
                },
            )
            dbk["total"] += 1
            if is_win:
                dbk["wins"] += 1
            elif is_loss:
                dbk["losses"] += 1
            if m.final_round > 0:
                dbk["rounds"].append(m.final_round)
            if m.total_gold_spent is not None:
                dbk["golds"].append(m.total_gold_spent)
            if m.kill_count is not None:
                dbk["kills"].append(m.kill_count)

            # Strategy breakdown
            sname = m.strategy or "未知"
            sbk = strat_buckets.setdefault(
                sname,
                {
                    "strategy": sname,
                    "initiator": m.strategy_initiator or "",
                    "total": 0,
                    "wins": 0,
                    "losses": 0,
                    "golds": [],
                    "kills": [],
                    "durs": [],
                },
            )
            if not sbk["initiator"] and m.strategy_initiator:
                sbk["initiator"] = m.strategy_initiator
            sbk["total"] += 1
            if is_win:
                sbk["wins"] += 1
            elif is_loss:
                sbk["losses"] += 1
            if m.total_gold_spent is not None:
                sbk["golds"].append(m.total_gold_spent)
            if m.kill_count is not None:
                sbk["kills"].append(m.kill_count)
            if m.duration_sec > 0:
                sbk["durs"].append(m.duration_sec)

            # Primary covenant breakdown
            if m.primary_covenant:
                pc = m.primary_covenant
                pstk = int((m.final_covenants or {}).get(pc, 0))
                pbk = prim_cov_buckets.setdefault(
                    pc,
                    {"covenant": pc, "total": 0, "wins": 0, "losses": 0, "stacks": []},
                )
                pbk["total"] += 1
                if is_win:
                    pbk["wins"] += 1
                elif is_loss:
                    pbk["losses"] += 1
                if pstk > 0:
                    pbk["stacks"].append(pstk)

            # All stacking covenant appearances
            for cov_name, stk in (m.final_covenants or {}).items():
                if stk <= 0:
                    continue
                cbk = cov_appear_buckets.setdefault(
                    cov_name, {"covenant": cov_name, "count": 0, "stacks": []}
                )
                cbk["count"] += 1
                cbk["stacks"].append(int(stk))

            # Non-stacking covenants
            # Older syncs also filed 0-layer stacking covenants here; keep only the real ones.
            for cov_name in m.active_non_stack_covenants or []:
                if cov_name in NON_STACKING_COVENANTS:
                    non_stack_counts[cov_name] = non_stack_counts.get(cov_name, 0) + 1
            if any(v > 0 for v in (m.final_covenants or {}).values()) or any(
                c in NON_STACKING_COVENANTS for c in (m.active_non_stack_covenants or [])
            ):
                covenant_matches += 1

            # Bosses (normal & secret)
            if m.boss_name:
                has_killed_normal = False
                for bpart in m.boss_name.split(" / "):
                    bname = bpart.strip()
                    if not bname or "未击杀" in bname:
                        continue
                    has_killed_normal = True
                    bbk = boss_buckets.setdefault(
                        bname, {"normal_kills": 0, "secret_kills": 0}
                    )
                    bbk["normal_kills"] += 1
                if has_killed_normal:
                    boss_kill_matches += 1
            if m.secret_boss_name:
                has_killed_secret = False
                for bpart in m.secret_boss_name.split(" / "):
                    bname = bpart.strip()
                    if not bname or "未击杀" in bname:
                        continue
                    has_killed_secret = True
                    bbk = boss_buckets.setdefault(
                        bname, {"normal_kills": 0, "secret_kills": 0}
                    )
                    bbk["secret_kills"] += 1
                if has_killed_secret:
                    secret_boss_kills += 1

            # Round distribution (by final_round)
            if m.final_round > 0:
                rbk = round_dist_buckets.setdefault(
                    m.final_round, {"wins": 0, "losses": 0}
                )
                if is_win:
                    rbk["wins"] += 1
                elif is_loss:
                    rbk["losses"] += 1

            # Tier timing (only matches with local rounds, grouped by win/loss)
            if m.rounds and (is_win or is_loss):
                ordered_rounds = sorted(m.rounds, key=lambda r: r.round_num)
                if is_win:
                    tier_win_samples += 1
                    curve_target = win_curve_buckets
                    reach_target = win_reach_buckets
                else:
                    tier_loss_samples += 1
                    curve_target = loss_curve_buckets
                    reach_target = loss_reach_buckets

                for rnd in ordered_rounds:
                    if rnd.round_num > 0 and rnd.shop_tier > 0:
                        curve_target.setdefault(rnd.round_num, []).append(rnd.shop_tier)

                for target_tier in range(2, 7):
                    for rnd in ordered_rounds:
                        if rnd.round_num > 0 and rnd.shop_tier >= target_tier:
                            reach_target[target_tier].append(rnd.round_num)
                            break

            # Operators in final squad
            for unit in m.final_squad or []:
                if not isinstance(unit, dict):
                    continue
                uname = str(unit.get("name") or "").strip()
                cid = str(unit.get("char_id") or uname).strip()
                if not cid and not uname:
                    continue
                obk = op_buckets.setdefault(
                    cid,
                    {
                        "char_id": str(unit.get("char_id") or ""),
                        "name": uname or cid,
                        "avatar_url": str(unit.get("avatar_url") or ""),
                        "picks": 0,
                        "wins": 0,
                        "upgraded_picks": 0,
                    },
                )
                if not obk["avatar_url"] and unit.get("avatar_url"):
                    obk["avatar_url"] = str(unit["avatar_url"])
                obk["picks"] += 1
                if is_win:
                    obk["wins"] += 1
                if bool(unit.get("is_upgraded") or unit.get("elite")):
                    obk["upgraded_picks"] += 1

        by_difficulty = [
            {
                "mode": b["mode"],
                "difficulty": b["difficulty"],
                "total": b["total"],
                "wins": b["wins"],
                "losses": b["losses"],
                "win_rate": _rate(b["wins"], b["total"]),
                "avg_final_round": _avg(b["rounds"]),
                "avg_gold_spent": _avg(b["golds"]),
                "avg_kill_count": _avg(b["kills"]),
            }
            for b in sorted(diff_buckets.values(), key=lambda x: (-x["total"], x["difficulty"]))
        ]

        by_strategy = [
            {
                "strategy": b["strategy"],
                "initiator": b["initiator"],
                "total": b["total"],
                "wins": b["wins"],
                "losses": b["losses"],
                "win_rate": _rate(b["wins"], b["total"]),
                "avg_gold_spent": _avg(b["golds"]),
                "avg_kill_count": _avg(b["kills"]),
                "avg_duration_sec": _avg(b["durs"]),
            }
            for b in sorted(strat_buckets.values(), key=lambda x: (-x["total"], -x["wins"], x["strategy"]))
        ]

        by_primary_covenant = [
            {
                "covenant": b["covenant"],
                "total": b["total"],
                "wins": b["wins"],
                "losses": b["losses"],
                "win_rate": _rate(b["wins"], b["total"]),
                "avg_stack": _avg(b["stacks"]),
                "max_stack": max(b["stacks"], default=0),
            }
            for b in sorted(prim_cov_buckets.values(), key=lambda x: (-x["total"], x["covenant"]))
        ]

        by_covenant_appearance = [
            {
                "covenant": b["covenant"],
                "count": b["count"],
                "avg_stack": _avg(b["stacks"]),
                "max_stack": max(b["stacks"], default=0),
            }
            for b in sorted(cov_appear_buckets.values(), key=lambda x: (-x["count"], x["covenant"]))
        ]

        by_non_stack_covenant = [
            {"covenant": k, "count": v}
            for k, v in sorted(non_stack_counts.items(), key=lambda kv: (-kv[1], kv[0]))
        ]

        covenants = [
            {
                "covenant": r["covenant"],
                "count": r["count"],
                "rate": r["count"] / covenant_matches if covenant_matches else 0.0,
                "avg_stack": r.get("avg_stack"),
                "max_stack": r.get("max_stack"),
                "stacking": r["stacking"],
            }
            for r in sorted(
                [dict(b, stacking=True) for b in by_covenant_appearance]
                + [dict(b, stacking=False) for b in by_non_stack_covenant],
                key=lambda x: (-x["count"], x["covenant"]),
            )
        ]

        by_boss = [
            {
                "boss_name": bname,
                "normal_kills": b["normal_kills"],
                "secret_kills": b["secret_kills"],
                "total_kills": b["normal_kills"] + b["secret_kills"],
            }
            for bname, b in sorted(
                boss_buckets.items(),
                key=lambda kv: (-(kv[1]["normal_kills"] + kv[1]["secret_kills"]), kv[0]),
            )
        ]

        top_operators = [
            {
                "char_id": b["char_id"],
                "name": b["name"],
                "avatar_url": b["avatar_url"],
                "picks": b["picks"],
                "wins": b["wins"],
                "win_rate": _rate(b["wins"], b["picks"]),
                "upgraded_picks": b["upgraded_picks"],
                "upgrade_rate": _rate(b["upgraded_picks"], b["picks"]),
            }
            for b in sorted(
                op_buckets.values(),
                key=lambda x: (-x["picks"], -x["wins"], x["name"]),
            )[:20]
        ]

        operator_winrates = [
            {
                "char_id": b["char_id"],
                "name": b["name"],
                "avatar_url": b["avatar_url"],
                "picks": b["picks"],
                "wins": b["wins"],
                "win_rate": _rate(b["wins"], b["picks"]),
                "upgrade_rate": _rate(b["upgraded_picks"], b["picks"]),
            }
            for b in sorted(
                (b for b in op_buckets.values() if b["picks"] >= MIN_OPERATOR_PICKS),
                key=lambda x: (-_rate(x["wins"], x["picks"]), -x["picks"], x["name"]),
            )
        ]

        reports = self.network_reports({m.match_id for m in filtered})
        captured = [m for m in filtered if m.match_id in reports]
        capture = capture_overview((m.mode, reports[m.match_id]) for m in captured)
        operator_grabs = operator_grab_rates(reports[m.match_id] for m in captured)
        for row in by_strategy:
            row["capture"] = capture_overview(
                (m.mode, reports[m.match_id]) for m in captured if (m.strategy or "未知") == row["strategy"]
            )

        max_dist_round = max(round_dist_buckets.keys(), default=0)
        round_distribution = [
            {
                "round": rnum,
                "wins": round_dist_buckets.get(rnum, {}).get("wins", 0),
                "losses": round_dist_buckets.get(rnum, {}).get("losses", 0),
            }
            for rnum in range(1, max_dist_round + 1)
        ]

        all_curve_rounds = sorted(
            set(win_curve_buckets.keys()) | set(loss_curve_buckets.keys())
        )
        tier_timing = {
            "sample": {
                "wins": tier_win_samples,
                "losses": tier_loss_samples,
            },
            "curve": [
                {
                    "round": rnum,
                    "win_avg_tier": _avg_or_none(win_curve_buckets.get(rnum, [])),
                    "loss_avg_tier": _avg_or_none(loss_curve_buckets.get(rnum, [])),
                    "win_n": len(win_curve_buckets.get(rnum, [])),
                    "loss_n": len(loss_curve_buckets.get(rnum, [])),
                }
                for rnum in all_curve_rounds
            ],
            "reach": [
                {
                    "tier": t,
                    "win_avg_round": _avg_or_none(win_reach_buckets[t]),
                    "loss_avg_round": _avg_or_none(loss_reach_buckets[t]),
                    "win_n": len(win_reach_buckets[t]),
                    "loss_n": len(loss_reach_buckets[t]),
                }
                for t in range(2, 7)
            ],
        }

        def _clean_final_covenants(m: MatchRecord) -> dict[str, int]:
            cleaned: dict[str, int] = {}
            for k, v in (m.final_covenants or {}).items():
                if not k:
                    continue
                iv = int(v or 0)
                if iv > 0:
                    cleaned[str(k)] = iv
            return cleaned

        # Chronological trend (oldest -> newest, up to latest 30 matches)
        recent_slice = list(reversed(filtered[:30]))
        recent_trend = [
            {
                "match_id": m.match_id,
                "started_at": m.started_at,
                "mode": m.mode,
                "difficulty": m.difficulty,
                "strategy": m.strategy,
                "strategy_initiator": m.strategy_initiator,
                "result": m.result,
                "final_round": m.final_round,
                "kill_count": m.kill_count,
                "skland_total_gold_spent": m.skland_total_gold_spent,
                "total_gold_spent": m.total_gold_spent,
                "skland_synced": bool(m.skland_synced),
                "capture_final_covenants": m.capture_final_covenants,
                "primary_covenant": m.primary_covenant,
                "primary_stack": int((m.final_covenants or {}).get(m.primary_covenant, 0))
                if m.primary_covenant
                else 0,
                "final_covenants": _clean_final_covenants(m),
                "duration_sec": m.duration_sec,
                "title_id": m.title_id,
            }
            for m in recent_slice
        ]

        # Matches with settlement covenant stacks (oldest -> newest)
        covenant_trend: list[dict[str, Any]] = []
        for m in reversed(filtered):
            if not (m.skland_synced or m.capture_final_covenants):
                continue
            covs = _clean_final_covenants(m)
            if not covs:
                continue
            covenant_trend.append(
                {
                    "match_id": m.match_id,
                    "started_at": m.started_at,
                    "mode": m.mode,
                    "difficulty": m.difficulty,
                    "strategy": m.strategy,
                    "strategy_initiator": m.strategy_initiator,
                    "result": m.result,
                    "final_round": m.final_round,
                    "kill_count": m.kill_count,
                    "skland_total_gold_spent": m.skland_total_gold_spent,
                    "total_gold_spent": m.total_gold_spent,
                    "title_id": m.title_id,
                    "final_covenants": covs,
                }
            )

        return {
            "filters": {
                "include_demo": bool(include_demo),
                "mode": mode_filter or "",
                "difficulty": diff_filter or "",
                "strategy": strat_filter or "",
            },
            "filter_options": {
                "modes": ["coop", "solo"],
                "difficulties": filter_difficulties,
                "strategies": filter_strategies,
            },
            "totals": {
                "total_matches": total_matches,
                "wins": wins,
                "losses": losses,
                "win_rate": _rate(wins, total_matches),
                "coop_matches": len(coop_list),
                "coop_wins": coop_wins,
                "coop_win_rate": _rate(coop_wins, len(coop_list)),
                "solo_matches": len(solo_list),
                "solo_wins": solo_wins,
                "solo_win_rate": _rate(solo_wins, len(solo_list)),
                "local_recorded_matches": sum(1 for m in filtered if len(m.rounds) > 0),
                "skland_synced_matches": sum(1 for m in filtered if m.skland_synced),
                "avg_duration_sec": _avg(dur_vals),
                "avg_final_round": _avg(rnd_vals),
                "avg_gold_spent": _avg(gold_vals),
                "avg_kill_count": _avg(kill_vals),
                "boss_kill_matches": boss_kill_matches,
                "secret_boss_kills": secret_boss_kills,
                "max_primary_stack": max_stack_info,
            },
            "by_difficulty": by_difficulty,
            "by_strategy": by_strategy,
            "by_primary_covenant": by_primary_covenant,
            "by_covenant_appearance": by_covenant_appearance,
            "by_non_stack_covenant": by_non_stack_covenant,
            "covenants": covenants,
            "covenant_matches": covenant_matches,
            "by_boss": by_boss,
            "top_operators": top_operators,
            "operator_winrates": operator_winrates,
            "operator_grab_rates": operator_grabs,
            "capture": capture,
            "round_distribution": round_distribution,
            "tier_timing": tier_timing,
            "recent_trend": recent_trend,
            "covenant_trend": covenant_trend,
        }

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
