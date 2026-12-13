"""Offline replay and accuracy audit tool for captured Stronghold Protocol sessions.

Usage:
    .venv\\Scripts\\python.exe tools\\replay_session.py samples\\session_20261206_124804
    .venv\\Scripts\\python.exe tools\\replay_session.py samples\\session_20261206_124804 --out-json samples\\replay_report.json
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from stronghold_stats.models import MatchRecord
from stronghold_stats.storage import MatchDatabase
from stronghold_stats.tracker import MatchTracker


def _configure_stdio() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def print_audit_report(
    match: MatchRecord,
    phase_counts: dict[str, int],
    process_s: float,
    decode_s: float,
    processed: int,
    covenant_ocr_calls: int,
) -> None:
    summary = match.compute_summary()
    print("=" * 88)
    print(f"离线回放核对报告  |  对局ID: {match.match_id}")
    print("=" * 88)
    print(f"  难度/模式   : {match.difficulty or '-'} / {match.mode}")
    print(f"  所选策略    : {match.strategy or '未识别'}")
    print(f"  敌方领袖    : {match.boss_name or '未识别'}")
    print(f"  对局结果    : {match.result}  |  最终回合: {match.final_round}")
    print(f"  核心 Ban(5) : {', '.join(match.banned_core_covenants) or '未识别'} ({len(match.banned_core_covenants)})")
    print(f"  附加 Ban(5) : {', '.join(match.banned_extra_covenants) or '未识别'} ({len(match.banned_extra_covenants)})")
    print(f"  可用盟约    : {', '.join(match.opening_covenants) or '未识别'} ({len(match.opening_covenants)})")
    print(f"  总漏怪(1-13): {summary['total_leaked']} 只")
    up_str = " -> ".join(f"R{u['round']}:{u['tier']}本" for u in summary["upgrade_timeline"]) or "无"
    print(f"  升本节点    : {up_str} (最高 {summary['max_shop_tier']} 本)")
    print(f"  主叠层盟约  : {match.primary_covenant or '-'} (终局峰值 {summary['final_primary_stack']} 层)")
    print("-" * 88)
    print(f"{'回合':<5} {'本数':<9} {'起始资金':<9} {'漏怪':<6} {'快照':<6} {'顶部可见盟约叠层 (Top 5)'}")
    print("-" * 88)
    for rnd in sorted(match.rounds, key=lambda r: r.round_num):
        tier_str = f"{rnd.shop_tier}本(↑)" if rnd.upgraded_to_tier else f"{rnd.shop_tier}本"
        leak_str = str(rnd.leaked_count) if rnd.round_num <= 13 else "-"
        snap_str = "OK" if rnd.snapshot_path else "-"
        top_covs = sorted(rnd.covenant_stacks.items(), key=lambda kv: kv[1], reverse=True)[:5]
        cov_str = "  ".join(f"{k}:{v}" for k, v in top_covs if v > 0) or "-"
        print(
            f"R{rnd.round_num:<4} {tier_str:<9} {rnd.starting_gold:<9} "
            f"{leak_str:<6} {snap_str:<6} {cov_str}"
        )
    print("-" * 88)
    proc_ms = (process_s * 1000.0 / processed) if processed else 0.0
    total_s = process_s + decode_s
    print(
        f"处理性能: {processed} 帧 | 纯识别 {process_s:.2f}s ({proc_ms:.1f} ms/帧) "
        f"| 含PNG解码 {total_s:.2f}s | 盟约OCR {covenant_ocr_calls} 次"
    )
    print(f"阶段分布: {dict(phase_counts)}")
    print("=" * 88)


def main(argv: list[str] | None = None) -> int:
    _configure_stdio()
    parser = argparse.ArgumentParser(description="离线回放实机截图目录并输出逐回合识别核对报表")
    parser.add_argument("session_dir", type=Path, help="包含 manifest.json 的采样目录")
    parser.add_argument("--step", type=int, default=1, help="抽帧步长（默认 1 = 逐帧全量回放）")
    parser.add_argument("--out-json", type=Path, default=None, help="将识别结果导出为 JSON 文件")
    parser.add_argument("--save-db", action="store_true", help="将回放出的真实战绩和快照写入本地 SQLite")
    parser.add_argument("--db", type=Path, default=ROOT / "data" / "stronghold_stats.db")
    parser.add_argument("--snapshots", type=Path, default=ROOT / "data" / "snapshots")
    args = parser.parse_args(argv)

    manifest_path = args.session_dir / "manifest.json"
    if not manifest_path.is_file():
        raise SystemExit(f"未找到 manifest.json: {manifest_path}")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    samples = manifest.get("samples", [])
    match_id = f"replay_{args.session_dir.name}"
    snapshots_dir = args.snapshots if args.save_db else (args.session_dir / "_replay_snapshots")

    tracker = MatchTracker(
        snapshots_dir=snapshots_dir,
        match_id=match_id,
        mode="coop",
    )

    decode_s = 0.0
    process_s = 0.0
    processed = 0
    finished_matches: list[MatchRecord] = []

    for idx in range(0, len(samples), max(1, args.step)):
        entry = samples[idx]
        if entry.get("is_black"):
            continue
        img_path = args.session_dir / entry["file"]
        if not img_path.is_file():
            continue
        td0 = time.perf_counter()
        bgr = cv2.imdecode(np.fromfile(str(img_path), dtype=np.uint8), cv2.IMREAD_COLOR)
        decode_s += time.perf_counter() - td0
        if bgr is None:
            continue
        processed += 1
        tp0 = time.perf_counter()
        done = tracker.process_frame(
            bgr,
            timestamp=entry.get("timestamp"),
            frame_index=int(entry.get("index", idx + 1)),
        )
        process_s += time.perf_counter() - tp0
        if done is not None:
            finished_matches.append(done)

    # If session ended before settlement screen, finalize active match
    if not finished_matches:
        tp0 = time.perf_counter()
        partial = tracker.finalize()
        process_s += time.perf_counter() - tp0
        if partial is not None:
            finished_matches.append(partial)

    if not finished_matches:
        print("未在采样目录中检测到有效的卫戍协议对局。")
        return 1

    match = finished_matches[0]
    print_audit_report(
        match,
        dict(tracker.phase_counts),
        process_s,
        decode_s,
        processed,
        tracker.parser.covenant_ocr_calls,
    )

    if args.out_json:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(
            json.dumps(match.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"已导出 JSON 报表: {args.out_json}")

    if args.save_db:
        db = MatchDatabase(db_path=args.db, snapshots_dir=args.snapshots)
        db.init_db()
        db.save_match(match)
        print(f"已写入 SQLite 数据库: {args.db} (match_id={match.match_id})")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
