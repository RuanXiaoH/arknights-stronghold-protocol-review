"""Launch the standalone post-match review window (auto-seeds demo data if empty)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from stronghold_stats.storage import MatchDatabase
from stronghold_stats.ui import launch_window


def main() -> None:
    parser = argparse.ArgumentParser(
        description="打开《明日方舟》卫戍协议独立赛后复盘统计窗口"
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=ROOT / "data" / "stronghold_stats.db",
        help="SQLite 数据库路径",
    )
    parser.add_argument(
        "--snapshots",
        type=Path,
        default=ROOT / "data" / "snapshots",
        help="回合战前快照目录",
    )
    parser.add_argument(
        "--no-demo",
        action="store_true",
        help="不自动生成演示数据（仅展示真实记录）",
    )
    parser.add_argument(
        "--match-id",
        type=str,
        default="",
        help="启动后直接打开指定对局详情",
    )
    args = parser.parse_args()

    db = MatchDatabase(db_path=args.db, snapshots_dir=args.snapshots)
    db.init_db()
    should_seed_demo = (not args.no_demo) and len(db.list_matches(include_demo=True)) == 0
    launch_window(
        db_path=args.db,
        snapshots_dir=args.snapshots,
        demo=should_seed_demo,
        initial_match_id=args.match_id.strip(),
    )


if __name__ == "__main__":
    main()
