"""pywebview standalone desktop window and JS API bridge for post-match review."""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any

from stronghold_stats.storage import MatchDatabase

WEB_DIR = Path(__file__).resolve().parent / "web"


class StatsApi:
    """Bridge methods exposed to the WebView2 frontend via window.pywebview.api."""

    def __init__(self, db: MatchDatabase) -> None:
        self.db = db

    def list_matches(
        self,
        strategy: str = "",
        mode: str = "",
        include_demo: bool = True,
    ) -> list[dict[str, Any]]:
        return self.db.list_matches(
            include_demo=bool(include_demo),
            strategy=strategy.strip() or None,
            mode=mode.strip() or None,
        )

    def get_match_detail(self, match_id: str) -> dict[str, Any] | None:
        match = self.db.get_match(str(match_id))
        if match is None:
            return None
        return match.to_dict()

    def get_snapshot_data_url(self, match_id: str, round_num: int) -> str | None:
        match = self.db.get_match(str(match_id))
        if match is None:
            return None
        target = next((r for r in match.rounds if r.round_num == int(round_num)), None)
        if target is None or not target.snapshot_path:
            return None

        base_dir = self.db.snapshots_dir.resolve()
        candidate = (base_dir / target.snapshot_path).resolve()
        try:
            if not candidate.is_relative_to(base_dir):
                return None
        except AttributeError:
            if base_dir not in candidate.parents and candidate != base_dir:
                return None

        if not candidate.is_file():
            return None

        raw = candidate.read_bytes()
        suffix = candidate.suffix.lower()
        mime = "image/webp" if suffix == ".webp" else "image/png"
        encoded = base64.b64encode(raw).decode("ascii")
        return f"data:{mime};base64,{encoded}"

    def delete_match(self, match_id: str) -> bool:
        return self.db.delete_match(str(match_id))


def launch_window(
    db_path: Path,
    snapshots_dir: Path,
    demo: bool = False,
) -> None:
    """Open the standalone post-match review window using Windows WebView2."""
    import webview

    db = MatchDatabase(db_path=db_path, snapshots_dir=snapshots_dir)
    db.init_db()
    if demo:
        db.ensure_demo_data()

    api = StatsApi(db)
    index_html = WEB_DIR / "index.html"
    if not index_html.is_file():
        raise FileNotFoundError(f"Frontend entry not found: {index_html}")

    webview.create_window(
        title="卫戍协议 · 赛后复盘统计",
        url=index_html.as_uri(),
        js_api=api,
        width=1380,
        height=860,
        min_size=(1080, 700),
        background_color="#0b0f15",
    )
    webview.start(gui="edgechromium")
