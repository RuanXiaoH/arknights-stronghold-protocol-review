"""CLI tool to fetch, inspect, dump, and sync Skland Stronghold Protocol history.

Usage:
    # Live fetch + save sanitized raw JSON (no credentials inside) for inspection:
    .venv\\Scripts\\python.exe tools\\skland_sync.py --cred <YOUR_CRED> --save-cred --dump-raw data\\skland_dump.json

    # Live fetch + merge into local SQLite database:
    .venv\\Scripts\\python.exe tools\\skland_sync.py --save-db

    # Offline import from a previously dumped raw JSON file:
    .venv\\Scripts\\python.exe tools\\skland_sync.py --import-json data\\skland_dump.json --limit 15
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from stronghold_stats.models import MatchRecord
from stronghold_stats.skland import (
    GarrisonResourceCatalog,
    SklandClient,
    SklandError,
    load_sync_credentials,
    apply_elite_equips,
    parse_skland_career,
    parse_skland_record,
    save_credentials,
    sync_records_to_db,
)
from stronghold_stats.storage import MatchDatabase


def _configure_stdio() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def _fmt_dur(sec: int) -> str:
    if sec <= 0:
        return "-"
    mins, rem = divmod(sec, 60)
    return f"{mins}m{rem:02d}s"


def print_career_summary(career: dict[str, Any]) -> None:
    if not career:
        return
    multi_tot = career.get("multi_total", 0)
    multi_win = career.get("multi_win", 0)
    multi_rate = career.get("multi_win_rate", 0.0) * 100.0
    single_tot = career.get("single_total", 0)
    single_win = career.get("single_win", 0)
    single_rate = career.get("single_win_rate", 0.0) * 100.0
    top_strats = ", ".join(
        f"{s['name']}({s['initiator_name']}):{s['count']}局"
        if s.get("initiator_name")
        else f"{s['name']}:{s['count']}局"
        for s in (career.get("top_strategies") or [])
    )
    tcnt = career.get("title_type_cnt") or {}
    radar = " / ".join(f"{k}:{v}" for k, v in tcnt.items())
    print("=" * 120)
    print(
        f"赛季生涯总览 | 博士: {career.get('player_name') or '-'} (Lv.{career.get('player_level', 0)}) "
        f"| 最高规程: {career.get('max_mode') or '-'} | 获赞: {career.get('total_be_like', 0)}"
    )
    print(
        f"  联机战绩: {multi_tot} 局 / {multi_win} 胜 ({multi_rate:.1f}%, 高难胜 {career.get('multi_hard_win', 0)})  |  "
        f"单人战绩: {single_tot} 局 / {single_win} 胜 ({single_rate:.1f}%)"
    )
    print(f"  常用盟约 Top3: {', '.join(career.get('top_bonds') or []) or '-'}")
    print(f"  常用策略 Top3: {top_strats or '-'}")
    print(f"  官方 6 维称号分布: {radar or '-'}")


def print_matches_table(
    matches: list[MatchRecord],
    *,
    season_id: str,
    limit: int = 20,
) -> None:
    total = len(matches)
    shown = matches[:limit] if (limit and limit > 0) else matches
    print("=" * 120)
    print(
        f"森空岛「卫戍协议」战绩列表  |  赛季: {season_id or '默认'}  |  "
        f"共 {total} 局（当前展示前 {len(shown)} 局）"
    )
    print("=" * 120)
    print(
        f"{'开始时间':<20} {'模式/难度':<14} {'策略(发起人)':<16} {'胜负/回合':<9} "
        f"{'耗时':<7} {'花费':<6} {'击杀':<5} {'常规Boss / 隐秘Boss':<24} {'主盟约':<10} {'干员'}"
    )
    print("-" * 120)
    for m in shown:
        mode_diff = f"{'单人' if m.mode == 'solo' else '联机'}/{m.difficulty}"
        strat = (
            f"{m.strategy}({m.strategy_initiator})"
            if m.strategy_initiator
            else (m.strategy or "-")
        )
        res_rnd = f"{'胜' if m.result == 'win' else '败'}/R{m.final_round}"
        gold_str = f"{m.skland_total_gold_spent}G" if m.skland_total_gold_spent is not None else "-"
        kill_str = str(m.kill_count) if m.kill_count is not None else "-"
        boss_parts = [p for p in (m.boss_name, f"隐:{m.secret_boss_name}" if m.secret_boss_name else "") if p]
        boss_str = " / ".join(boss_parts) or "-"
        if len(boss_str) > 23:
            boss_str = boss_str[:22] + "…"
        prim = (
            f"{m.primary_covenant}:{m.final_covenants.get(m.primary_covenant, 0)}"
            if m.primary_covenant
            else "-"
        )
        upgraded_cnt = sum(1 for u in m.final_squad if u.get("is_upgraded"))
        squad_str = f"{len(m.final_squad)}人({upgraded_cnt}进)" if m.final_squad else "0人"
        print(
            f"{m.started_at:<20} {mode_diff:<14} {strat:<16} {res_rnd:<9} "
            f"{_fmt_dur(m.duration_sec):<7} {gold_str:<6} {kill_str:<5} {boss_str:<24} {prim:<10} {squad_str}"
        )
    print("=" * 120)


def main(argv: list[str] | None = None) -> int:
    _configure_stdio()
    parser = argparse.ArgumentParser(description="同步森空岛「卫戍协议」历史战绩并合并到本地数据库")
    parser.add_argument("--cred", type=str, default="", help="森空岛 cred 凭证（也可通过环境变量 SKLAND_CRED 或本地保存文件提供）")
    parser.add_argument("--save-cred", action="store_true", help="将 cred 及绑定角色 UID 保存到本地 data/skland_auth.json（已加入 .gitignore）")
    parser.add_argument("--season", type=str, default="", help="指定赛季 ID（如 act3autochess；留空则自动取最新赛季）")
    parser.add_argument("--limit", type=int, default=20, help="终端展示的最大对局行数（0 表示全部展示，默认 20）")
    parser.add_argument("--dump-raw", type=Path, default=None, help="将脱敏后的原始 API 响应导出为 JSON 文件（不含 cred/token）")
    parser.add_argument("--import-json", type=Path, default=None, help="从离线导出的 JSON 文件解析并导入（不发起网络请求）")
    parser.add_argument("--save-db", action="store_true", help="将解析结果与生涯总览合并/写入本地 SQLite 数据库")
    parser.add_argument("--auth-file", type=Path, default=ROOT / "data" / "skland_auth.json")
    parser.add_argument("--cache-file", type=Path, default=ROOT / "data" / "skland_resource_cache.json")
    parser.add_argument("--db", type=Path, default=ROOT / "data" / "stronghold_stats.db")
    parser.add_argument("--snapshots", type=Path, default=ROOT / "data" / "snapshots")
    args = parser.parse_args(argv)

    resource_data: dict[str, Any]
    history_data: dict[str, Any]
    career_data: dict[str, Any] = {}
    selected_season = args.season.strip()
    role = None

    if args.import_json:
        if not args.import_json.is_file():
            raise SystemExit(f"未找到离线 JSON 文件: {args.import_json}")
        bundle = json.loads(args.import_json.read_text(encoding="utf-8"))
        resource_data = bundle.get("resource") or {}
        history_data = bundle.get("history") or {}
        career_data = bundle.get("career") or {}
        if not selected_season:
            selected_season = str(bundle.get("season_id") or "")
        catalog = GarrisonResourceCatalog.from_api_data(resource_data)
        if not selected_season:
            selected_season = catalog.default_season_id
    else:
        saved = load_sync_credentials(args.auth_file)
        cred = (args.cred or saved.get("cred") or "").strip()
        if not cred:
            print(
                "错误：未提供森空岛 cred 凭证。\n"
                "请使用 --cred <你的cred>（或设置环境变量 SKLAND_CRED），可加 --save-cred 保存到本地。"
            )
            return 2

        if cred != saved.get("cred"):
            saved = {}
        try:
            client = SklandClient(
                cred,
                uid=str(saved.get("uid") or ""),
                channel_master_id=str(saved.get("channel_master_id") or "1"),
                device_id=str(saved.get("device_id") or ""),
            )
            binding = client.get_arknights_binding()
            role = (binding["uid"], binding["channel_master_id"])
            print(
                f"已连接森空岛角色: {binding.get('nick_name') or '博士'} "
                f"(UID: {binding['uid']}, {binding.get('channel_name') or binding['channel_master_id']})"
            )
            if args.save_cred:
                save_credentials(
                    args.auth_file,
                    cred=cred,
                    uid=binding["uid"],
                    nick_name=binding.get("nick_name", ""),
                    channel_name=binding.get("channel_name", ""),
                    channel_master_id=binding.get("channel_master_id", "1"),
                    device_id=str(saved.get("device_id") or ""),
                )
                print(f"已本地保存凭据到: {args.auth_file}")

            resource_data = client.get_garrison_resource(season_id=selected_season)
            catalog = GarrisonResourceCatalog.from_api_data(resource_data)
            catalog.save_cache(args.cache_file)
            if not selected_season:
                selected_season = catalog.default_season_id

            history_data = client.get_garrison_history(season_id=selected_season)
            try:
                career_data = client.get_garrison_career(season_id=selected_season)
            except SklandError as exc:
                print(f"提示：生涯统计拉取失败（不影响战绩同步）: {exc}")
        except SklandError as exc:
            print(f"森空岛同步失败: {exc}")
            return 1

    if args.dump_raw:
        args.dump_raw.parent.mkdir(parents=True, exist_ok=True)
        sanitized = {
            "season_id": selected_season,
            "resource": resource_data,
            "history": history_data,
            "career": career_data,
        }
        args.dump_raw.write_text(
            json.dumps(sanitized, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"已导出脱敏原始数据（不含 cred/token）: {args.dump_raw}")

    raw_records = history_data.get("records") if isinstance(history_data, dict) else []
    records = [r for r in (raw_records or []) if isinstance(r, dict)]
    apply_elite_equips(records, career_data)
    career_summary = (
        parse_skland_career(career_data, catalog, season_id=selected_season, role=role)
        if isinstance(career_data, dict) and career_data.get("career")
        else None
    )
    if career_summary:
        print_career_summary(career_summary)

    if args.save_db:
        db = MatchDatabase(db_path=args.db, snapshots_dir=args.snapshots)
        db.init_db()
        res = sync_records_to_db(records, catalog, db, season_id=selected_season)
        if career_summary:
            db.save_career(career_summary)
        print_matches_table(res["matches"], season_id=res["season_id"], limit=args.limit)
        print(
            f"SQLite 同步完成 ({args.db}): 共 {res['total_records']} 局 | "
            f"自动合并本地对局 {res['merged_local']} 局 | 新增独立战绩 {res['standalone_saved']} 局"
            + (" | 生涯总览已更新" if career_summary else "")
        )
    else:
        parsed = [
            parse_skland_record(r, catalog)
            for r in records
            if not selected_season or not r.get("activityId") or str(r.get("activityId")) == selected_season
        ]
        print_matches_table(parsed, season_id=selected_season, limit=args.limit)
        print("（当前仅预览，添加 --save-db 可写入并自动合并到本地 SQLite 数据库）")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
