"""Entry point of the release build (and of `python -m stronghold_stats`).

    卫戍协议复盘.exe              open the review window (background recording included)
    卫戍协议复盘.exe --watch ...  run the screenshot watcher; the window starts this itself

Data lives in a `data` folder next to the exe (or the repository root when
run from source), so the tool stays portable.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def app_root() -> Path:
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def data_dir() -> Path:
    path = app_root() / "data"
    path.mkdir(parents=True, exist_ok=True)
    return path


def run_watch(argv: list[str]) -> int:
    # A windowed exe has no usable (or only a block-buffered) stdout: write the
    # watcher's output straight to its log, a line at a time.
    log = os.environ.get("STRONGHOLD_WATCH_LOG")
    if log and (is_frozen() or sys.stdout is None):
        stream = open(log, "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = stream
    from stronghold_stats.edition import LITE_NO_SCREENSHOT, screenshot_available

    if not screenshot_available():
        print(LITE_NO_SCREENSHOT)
        return 2
    if not is_frozen():
        tools = app_root() / "tools"
        if str(tools) not in sys.path:
            sys.path.insert(0, str(tools))
    import live_watch  # bundled as a module in the release build

    return int(live_watch.main(argv) or 0)


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args[:1] == ["--watch"]:
        return run_watch(args[1:])

    from stronghold_stats.storage import MatchDatabase
    from stronghold_stats.ui import launch_window

    data = data_dir()
    db_path = data / "stronghold_stats.db"
    snapshots = data / "snapshots"
    db = MatchDatabase(db_path=db_path, snapshots_dir=snapshots)
    db.init_db()
    launch_window(db_path=db_path, snapshots_dir=snapshots, demo=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
