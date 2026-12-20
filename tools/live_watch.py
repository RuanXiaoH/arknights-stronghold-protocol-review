"""Lightweight real-time Stronghold Protocol watcher with killCnt audit & Skland auto-sync.

Strictly read-only (MaaFramework Win32 capture, no input, no memory reads, no hooks).
Captures frames in RAM at --interval (default 0.5s in match, 1.5s while idle in lobby),
saves ONLY compact WebP pre-battle snapshots, writes the match to SQLite on settlement,
and optionally syncs Skland to merge total gold spent, killCnt, Boss/Secret Boss,
final squad, and complete covenants.

Usage:
    .venv\\Scripts\\python.exe tools\\live_watch.py
    .venv\\Scripts\\python.exe tools\\live_watch.py --mode solo --interval 0.5
    .venv\\Scripts\\python.exe tools\\live_watch.py --continuous
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from stronghold_stats.capture import (
    ArknightsCapture,
    analyze_frame,
    find_arknights_windows,
)
from stronghold_stats.models import MatchRecord
from stronghold_stats.settings import load_settings
from stronghold_stats.skland import (
    GarrisonResourceCatalog,
    SklandClient,
    SklandError,
    load_sync_credentials,
    parse_skland_career,
    sync_records_to_db,
)
from stronghold_stats.storage import MatchDatabase
from stronghold_stats.tracker import MatchTracker
from stronghold_stats.vision import DEFAULT_ROIS, FrameObservation, FrameParser, GamePhase, RoiBox
from stronghold_stats.vision.parser import crop_roi

# Red Boss-stage enemy counter ('42/73', '61/169') at top-center-left during R9/R14/R15 Boss fights
BOSS_COUNTER_ROI = DEFAULT_ROIS["boss_counter_box"]


def _configure_stdio() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def _parse_xy_pair(text: str) -> tuple[int, int] | None:
    if not text:
        return None
    m = re.search(r"(\d+)\s*/\s*(\d+)", text)
    if not m:
        return None
    return int(m.group(1)), int(m.group(2))


class KillAuditCollector:
    """Tracks per-round enemy totals (normal + Boss stage) and joint defense rounds for killCnt auditing."""

    def __init__(self) -> None:
        self.normal_round_totals: dict[int, int] = {}
        self.boss_round_totals: dict[int, int] = {}
        self.joint_defense_rounds: dict[int, int] = {}
        self._normal_candidates: dict[int, int] = {}
        self._boss_candidates: dict[int, int] = {}

    def _read_boss_bar_total(self, bgr: np.ndarray, parser: FrameParser) -> int | None:
        crop = crop_roi(bgr, BOSS_COUNTER_ROI)
        if crop.size == 0:
            return None
        hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
        red_pink = (
            ((hsv[:, :, 0] <= 15) | (hsv[:, :, 0] >= 150))
            & (hsv[:, :, 1] >= 70)
            & (hsv[:, :, 2] >= 80)
        )
        if float(np.mean(red_pink)) < 0.04:
            return None

        # Try full crop first, then right 78% (skipping the small left skull icon)
        h, w = crop.shape[:2]
        for sub in (crop, crop[:, int(w * 0.20):]):
            txt = parser.ocr.read_text(sub, use_det=False, min_score=0.20)
            pair = _parse_xy_pair(txt)
            if pair is not None:
                x_val, y_val = pair
                if 10 <= y_val <= 400 and x_val <= y_val:
                    return y_val
        return None

    def _read_normal_combat_total(self, bgr: np.ndarray, parser: FrameParser) -> int | None:
        status_crop = crop_roi(bgr, DEFAULT_ROIS["top_center_status"])
        if status_crop.size == 0:
            return None
        sh, sw = status_crop.shape[:2]
        xy_crop = status_crop[int(sh * 0.18):int(sh * 0.82), int(sw * 0.42):int(sw * 0.92)]
        txt = parser.ocr.read_text(xy_crop, use_det=False, min_score=0.25)
        pair = _parse_xy_pair(txt)
        if pair is None:
            return None
        x_val, y_val = pair
        if 1 <= y_val <= 200 and x_val <= y_val:
            return y_val
        return None

    def observe(
        self,
        bgr: np.ndarray,
        obs: FrameObservation,
        current_round: int,
        parser: FrameParser,
    ) -> None:
        if current_round <= 0:
            return

        if obs.phase == GamePhase.JOINT_DEFENSE:
            self.joint_defense_rounds[current_round] = (
                self.joint_defense_rounds.get(current_round, 0) + 1
            )
            return

        # Lock normal combat enemy total Y once seen twice for a round (R1..R13)
        if (
            obs.phase == GamePhase.COMBAT
            and 1 <= current_round <= 13
            and current_round not in self.normal_round_totals
        ):
            y_val = self._read_normal_combat_total(bgr, parser)
            if y_val is not None:
                if self._normal_candidates.get(current_round) == y_val:
                    self.normal_round_totals[current_round] = y_val
                else:
                    self._normal_candidates[current_round] = y_val

        # Lock Boss-stage enemy total Y on R9 (极速模拟) or R14/R15 (常规/终极模拟)
        if (
            obs.phase in (GamePhase.IDLE, GamePhase.COMBAT)
            and current_round >= 9
            and current_round not in self.boss_round_totals
        ):
            boss_y = self._read_boss_bar_total(bgr, parser)
            if boss_y is not None:
                if self._boss_candidates.get(current_round) == boss_y:
                    self.boss_round_totals[current_round] = boss_y
                else:
                    self._boss_candidates[current_round] = boss_y

    def build_summary(self, match: MatchRecord) -> dict[str, Any]:
        # Avoid double-counting a round if it appeared in both normal and boss totals (e.g. R9 Boss)
        normal_only = {
            r: y
            for r, y in sorted(self.normal_round_totals.items())
            if r not in self.boss_round_totals
        }
        boss_only = dict(sorted(self.boss_round_totals.items()))
        normal_total = sum(normal_only.values())
        boss_total = sum(boss_only.values())
        leaked_r1_13 = sum(r.leaked_count for r in match.rounds if r.round_num <= 13)
        est_normal_kills = max(0, normal_total - leaked_r1_13)

        summary: dict[str, Any] = {
            "normal_round_totals": normal_only,
            "boss_round_totals": boss_only,
            "normal_enemy_total": normal_total,
            "boss_enemy_total": boss_total,
            "total_leaked_r1_13": leaked_r1_13,
            "estimated_normal_kills": est_normal_kills,
            "joint_defense_rounds": dict(sorted(self.joint_defense_rounds.items())),
            "skland_kill_count": match.kill_count,
            "delta_vs_normal": (
                match.kill_count - est_normal_kills if match.kill_count is not None else None
            ),
            "delta_vs_normal_plus_boss": (
                match.kill_count - (est_normal_kills + boss_total)
                if match.kill_count is not None
                else None
            ),
        }
        return summary


def print_live_summary(
    match: MatchRecord,
    kill_summary: dict[str, Any],
    phase_counts: dict[str, int],
    covenant_ocr_calls: int,
) -> None:
    summary = match.compute_summary()
    print("\n" + "=" * 96)
    print(f"实机对局复盘核对报告  |  对局ID: {match.match_id}  |  森空岛已同步: {'是' if match.skland_synced else '否'}")
    print("=" * 96)
    strat_str = (
        f"{match.strategy}({match.strategy_initiator})"
        if match.strategy_initiator
        else (match.strategy or "未识别")
    )
    print(f"  难度/模式   : {match.difficulty or '-'} / {'单人' if match.mode == 'solo' else '联机'}")
    print(f"  所选策略    : {strat_str}")
    print(f"  常规 Boss   : {match.boss_name or '未识别'}  |  隐秘 Boss: {match.secret_boss_name or '-'}")
    print(f"  结果/回合   : {match.result} / R{match.final_round}")
    print(f"  核心 Ban(5) : {', '.join(match.banned_core_covenants) or '未识别'}")
    print(f"  附加 Ban(5) : {', '.join(match.banned_extra_covenants) or '未识别'}")
    gold_str = f"{match.skland_total_gold_spent}G" if match.skland_total_gold_spent is not None else "待同步"
    print(f"  总漏怪(1-13): {summary['total_leaked']} 只  |  森空岛总花费: {gold_str}  |  森空岛总击杀: {match.kill_count if match.kill_count is not None else '待同步'}")
    up_str = " -> ".join(f"R{u['round']}:{u['tier']}本" for u in summary["upgrade_timeline"]) or "无"
    print(f"  升本节点    : {up_str} (最高 {summary['max_shop_tier']} 本)")
    if match.final_covenants:
        fc_str = "  ".join(f"{k}:{v}" for k, v in list(match.final_covenants.items())[:6])
        print(f"  终局盟约    : {fc_str}")
    if match.active_non_stack_covenants:
        print(f"  已点亮无层数: {', '.join(match.active_non_stack_covenants)}")
    if match.final_squad:
        sq_str = ", ".join(
            f"{u['name']}{'(进)' if u.get('is_upgraded') else ''}" for u in match.final_squad
        )
        print(f"  终局阵容    : {sq_str}")

    print("-" * 96)
    print(f"{'回合':<5} {'本数':<9} {'起始资金':<9} {'出怪Y':<7} {'漏怪':<6} {'快照':<6} {'顶部可见盟约叠层 (Top 5)'}")
    print("-" * 96)
    norm_y = kill_summary["normal_round_totals"]
    boss_y = kill_summary["boss_round_totals"]
    for rnd in sorted(match.rounds, key=lambda r: r.round_num):
        tier_str = f"{rnd.shop_tier}本(↑)" if rnd.upgraded_to_tier else f"{rnd.shop_tier}本"
        leak_str = str(rnd.leaked_count) if rnd.round_num <= 13 else "-"
        snap_str = "OK" if rnd.snapshot_path else "-"
        y_str = (
            f"B:{boss_y[rnd.round_num]}"
            if rnd.round_num in boss_y
            else (str(norm_y[rnd.round_num]) if rnd.round_num in norm_y else "-")
        )
        top_covs = sorted(rnd.covenant_stacks.items(), key=lambda kv: kv[1], reverse=True)[:5]
        cov_str = "  ".join(f"{k}:{v}" for k, v in top_covs if v > 0) or "-"
        print(
            f"R{rnd.round_num:<4} {tier_str:<9} {rnd.starting_gold:<9} "
            f"{y_str:<7} {leak_str:<6} {snap_str:<6} {cov_str}"
        )

    print("-" * 96)
    print("killCnt 专项对账:")
    print(
        f"  常规回合出怪总计: {kill_summary['normal_enemy_total']} | "
        f"漏怪(R1-13): {kill_summary['total_leaked_r1_13']} | "
        f"常规推算击杀: {kill_summary['estimated_normal_kills']}"
    )
    print(
        f"  Boss 阶段总出怪 : {kill_summary['boss_enemy_total']} ({kill_summary['boss_round_totals']}) | "
        f"联防出现回合: {kill_summary['joint_defense_rounds'] or '无'}"
    )
    if kill_summary["skland_kill_count"] is not None:
        print(
            f"  森空岛官方 killCnt = {kill_summary['skland_kill_count']} | "
            f"与常规推算差值 Δ = {kill_summary['delta_vs_normal']:+d} | "
            f"与(常规+Boss出怪)差值 Δ = {kill_summary['delta_vs_normal_plus_boss']:+d}"
        )
    print(f"  盟约 OCR 总次数: {covenant_ocr_calls} 次 | 阶段分布: {phase_counts}")
    print("=" * 96)


def _sync_after_match(
    local_match: MatchRecord,
    db: MatchDatabase,
    *,
    auth_file: Path,
    cache_file: Path,
    wait_sec: int,
    season_id: str = "",
) -> MatchRecord:
    if wait_sec > 0 and load_sync_credentials(auth_file).get("cred"):
        print(f"[森空岛] 等待 {wait_sec} 秒让服务器落盘本局战绩...")
        time.sleep(wait_sec)

    saved = load_sync_credentials(auth_file)
    cred = str(saved.get("cred") or "").strip()
    if not cred:
        print(f"[森空岛] 未找到本地凭据 ({auth_file})，跳过自动同步。")
        return local_match

    try:
        client = SklandClient(
            cred,
            uid=str(saved.get("uid") or ""),
            channel_master_id=str(saved.get("channel_master_id") or "1"),
            device_id=str(saved.get("device_id") or ""),
        )
        binding = client.get_arknights_binding()
        target_season = str(season_id or "").strip()
        resource_data = client.get_garrison_resource(season_id=target_season)
        catalog = GarrisonResourceCatalog.from_api_data(resource_data)
        catalog.save_cache(cache_file)
        if not target_season:
            target_season = catalog.default_season_id

        history_data = client.get_garrison_history(season_id=target_season)
        records = history_data.get("records") if isinstance(history_data, dict) else []
        res = sync_records_to_db(records or [], catalog, db, season_id=target_season)
        print(
            f"[森空岛] 同步完成: 拉取 {res['total_records']} 局 | "
            f"合并本地 {res['merged_local']} 局 | 新增独立 {res['standalone_saved']} 局"
        )
        try:
            career_data = client.get_garrison_career(season_id=target_season)
            if isinstance(career_data, dict) and career_data.get("career"):
                db.save_career(parse_skland_career(
                    career_data, catalog, season_id=target_season,
                    role=(binding["uid"], binding["channel_master_id"]),
                ))
        except SklandError as exc:
            print(f"[森空岛] 生涯同步跳过: {exc}")

        reloaded = db.get_match(local_match.match_id)
        return reloaded or local_match
    except (SklandError, Exception) as exc:
        print(f"[森空岛] 自动同步失败（本地数据已安全入库）: {exc}")
        return local_match


def _launch_review_popup(
    match_id: str,
    *,
    db_path: Path,
    snapshots_dir: Path,
) -> None:
    preview_script = ROOT / "tools" / "preview_ui.py"
    if not preview_script.is_file():
        return
    cmd = [
        sys.executable,
        str(preview_script),
        "--db",
        str(db_path),
        "--snapshots",
        str(snapshots_dir),
        "--no-demo",
        "--match-id",
        str(match_id),
    ]
    try:
        subprocess.Popen(cmd, cwd=str(ROOT))
        print(f"[复盘窗口] 已自动弹出对局复盘窗口 ({match_id})")
    except OSError as exc:
        print(f"[复盘窗口] 自动弹出失败: {exc}")


def run_live_watch(args: argparse.Namespace) -> int:
    print("=" * 72)
    print("明日方舟「卫戍协议」实机轻量监听 + killCnt 实验工具")
    print("只读截图（不写 2K PNG 盘，仅在休整结束保存 WebP 站位快照），按 Ctrl+C 随时结束")
    print("=" * 72)

    win = None
    while win is None:
        windows = find_arknights_windows()
        if windows:
            win = windows[0]
            break
        print(f"[{datetime.now().strftime('%H:%M:%S')}] 未检测到《明日方舟》游戏窗口，3 秒后重试...")
        try:
            time.sleep(3.0)
        except KeyboardInterrupt:
            print("\n已取消监听。")
            return 0

    cap = ArknightsCapture()
    method = cap.connect(win.hwnd, method_name=args.method)
    first_bgr = cap.grab()
    diag = analyze_frame(first_bgr)
    print(
        f"已连接窗口: {win.title} ({win.class_name}) | "
        f"方式: {method} | 分辨率: {diag.width}x{diag.height} | "
        f"巡检间隔: {args.interval:.2f}s (大厅空闲 {max(args.interval, 1.5):.1f}s)"
    )
    print("请开始你的卫戍协议对局，程序将自动追踪开局 Ban 位、策略、回合节奏、出怪与漏怪...\n")

    db = MatchDatabase(db_path=args.db, snapshots_dir=args.snapshots)
    if not args.no_save_db:
        db.init_db()

    while True:
        tracker = MatchTracker(snapshots_dir=args.snapshots, mode=args.mode)
        kill_audit = KillAuditCollector()
        last_log_phase: GamePhase | None = None
        last_log_round: int = 0
        last_log_tier: int = 1
        last_log_leaks: dict[int, int] = {}
        logged_opening = False
        logged_strategy = ""
        logged_gold_rounds: set[int] = set()
        finished: MatchRecord | None = None

        try:
            while True:
                t_loop = time.perf_counter()
                try:
                    bgr = cap.grab()
                except Exception as exc:
                    print(f"[{datetime.now().strftime('%H:%M:%S')}] 抓帧暂时失败（窗口可能最小化）: {exc}")
                    time.sleep(max(1.0, args.interval))
                    continue

                if analyze_frame(bgr[::4, ::4]).is_black:
                    time.sleep(max(args.interval, 1.5) if not tracker._active else args.interval)
                    continue

                now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                need_gold = (
                    tracker._current_round == 0
                    or tracker._current_round not in tracker._starting_gold_locked
                    or tracker._last_phase != GamePhase.PREP
                )
                obs = tracker.parser.observe_frame(
                    bgr,
                    need_opening_info=(not tracker._opening_locked) or tracker._opening_is_solo,
                    need_gold=need_gold,
                    read_covenants=False,
                    current_shop_tier=tracker._current_shop_tier,
                    is_solo=(tracker._detected_mode == "solo"),
                )
                done = tracker.process_observation(
                    obs,
                    frame_bgr=bgr,
                    timestamp=now_str,
                    run_deferred_ocr=True,
                )
                kill_audit.observe(bgr, obs, tracker._current_round, tracker.parser)

                # Concise live transition logging
                ts_short = now_str[11:]
                if tracker._opening_locked and not logged_opening and tracker._match:
                    m = tracker._match
                    print(
                        f"[{ts_short}] [开局1/3锁定] {m.difficulty} | {m.boss_name} | "
                        f"核心Ban: {','.join(m.banned_core_covenants)} | 附加Ban: {','.join(m.banned_extra_covenants)}"
                    )
                    logged_opening = True
                if tracker._candidate_strategy and tracker._candidate_strategy != logged_strategy:
                    logged_strategy = tracker._candidate_strategy
                    print(f"[{ts_short}] [策略2/3] 当前选中策略: {logged_strategy}")
                if obs.phase != last_log_phase or tracker._current_round != last_log_round:
                    last_log_phase = obs.phase
                    last_log_round = tracker._current_round
                    if obs.phase != GamePhase.IDLE:
                        print(f"[{ts_short}] [阶段] {obs.phase.value} | R{tracker._current_round}")
                if tracker._current_shop_tier > last_log_tier:
                    last_log_tier = tracker._current_shop_tier
                    print(f"[{ts_short}] [升本] R{tracker._current_round} 升至 {last_log_tier} 本")
                rnum = tracker._current_round
                if rnum in tracker._starting_gold_locked and rnum not in logged_gold_rounds:
                    rnd_obj = tracker._rounds.get(rnum)
                    if rnd_obj is not None:
                        logged_gold_rounds.add(rnum)
                        print(f"[{ts_short}] [资金] R{rnum} 起始资金锁定: {rnd_obj.starting_gold}G")
                if 1 <= rnum <= 13:
                    rnd_obj = tracker._rounds.get(rnum)
                    if rnd_obj and rnd_obj.leaked_count > last_log_leaks.get(rnum, 0):
                        last_log_leaks[rnum] = rnd_obj.leaked_count
                        print(f"[{ts_short}] [漏怪] R{rnum} 当前漏怪: {rnd_obj.leaked_count} 只")

                if done is not None:
                    finished = done
                    print(f"\n[{ts_short}] 检测到结算界面，对局记录完成！")
                    break

                elapsed = time.perf_counter() - t_loop
                target_interval = (
                    max(args.interval, 1.5)
                    if (not tracker._active and obs.phase == GamePhase.IDLE)
                    else args.interval
                )
                sleep_s = max(0.05, target_interval - elapsed)
                time.sleep(sleep_s)

        except KeyboardInterrupt:
            print("\n收到手动停止指令，正在汇总当前对局...")
            finished = tracker.finalize()

        if finished is not None:
            app_settings = load_settings(args.db.parent / "app_settings.json")
            pre_kill_summary = kill_audit.build_summary(finished)
            if pre_kill_summary.get("normal_enemy_total", 0) > 0:
                finished.normal_enemy_total = int(pre_kill_summary["normal_enemy_total"])
            if not args.no_save_db:
                db.save_match(finished)
                print(f"[数据库] 已保存本地对局: {finished.match_id} -> {args.db}")
            should_sync = (
                (not args.no_skland)
                and (not args.no_save_db)
                and bool(app_settings.get("skland_auto_sync_after_match", True))
            )
            if should_sync:
                wait_sec = (
                    args.skland_wait
                    if args.skland_wait is not None
                    else int(app_settings.get("skland_sync_wait_sec", 8))
                )
                finished = _sync_after_match(
                    finished,
                    db,
                    auth_file=args.auth_file,
                    cache_file=args.cache_file,
                    wait_sec=wait_sec,
                )

            kill_summary = kill_audit.build_summary(finished)
            print_live_summary(
                finished,
                kill_summary,
                dict(tracker.phase_counts),
                tracker.parser.covenant_ocr_calls,
            )

            audit_path = args.db.parent / f"live_audit_{finished.match_id}.json"
            audit_path.parent.mkdir(parents=True, exist_ok=True)
            audit_payload = {
                "match": finished.to_dict(),
                "kill_audit": kill_summary,
                "phase_counts": dict(tracker.phase_counts),
                "covenant_ocr_calls": tracker.parser.covenant_ocr_calls,
            }
            audit_path.write_text(
                json.dumps(audit_payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            print(f"已导出本局实机核对报告: {audit_path}")

            should_popup = (
                (not args.no_popup)
                and (not args.no_save_db)
                and bool(app_settings.get("auto_popup_after_match", True))
            )
            if should_popup:
                _launch_review_popup(
                    finished.match_id,
                    db_path=args.db,
                    snapshots_dir=args.snapshots,
                )
        else:
            print("未检测到进行中的卫戍协议对局。")

        if not args.continuous:
            break
        print("\n继续监听下一局（按 Ctrl+C 退出）...\n")

    return 0


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="明日方舟「卫戍协议」轻量实机监听器（带 killCnt 对账与森空岛自动同步）"
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=0.5,
        help="对局中抓帧间隔秒数（默认 0.5s，大厅空闲自动降频至 1.5s）",
    )
    parser.add_argument("--method", type=str, default="auto", help="截屏方式（auto / FramePool / PrintWindow 等）")
    parser.add_argument("--mode", choices=("coop", "solo"), default="coop", help="默认模式提示（森空岛同步后自动校正）")
    parser.add_argument("--continuous", action="store_true", help="打完一局后不退出，继续监听下一局")
    parser.add_argument("--no-skland", action="store_true", help="结算后不自动调用森空岛同步")
    parser.add_argument("--skland-wait", type=int, default=None, help="结算后等待森空岛落盘的秒数（默认读取应用设置）")
    parser.add_argument("--no-popup", action="store_true", help="结算后不自动弹出复盘窗口")
    parser.add_argument("--no-save-db", action="store_true", help="仅打印与导出 JSON 报告，不写入 SQLite")
    parser.add_argument("--auth-file", type=Path, default=ROOT / "data" / "skland_auth.json")
    parser.add_argument("--cache-file", type=Path, default=ROOT / "data" / "skland_resource_cache.json")
    parser.add_argument("--db", type=Path, default=ROOT / "data" / "stronghold_stats.db")
    parser.add_argument("--snapshots", type=Path, default=ROOT / "data" / "snapshots")
    return parser


def main(argv: list[str] | None = None) -> int:
    _configure_stdio()
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    return run_live_watch(args)


if __name__ == "__main__":
    raise SystemExit(main())
