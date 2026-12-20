"""pywebview standalone desktop window and JS API bridge for post-match review."""

from __future__ import annotations

import base64
import threading
from pathlib import Path
from typing import Any
from urllib.parse import quote

from stronghold_stats.net import capture_status
from stronghold_stats.net.recording import RecordingSession
from stronghold_stats.net.review import import_capture
from stronghold_stats.edition import edition, screenshot_available
from stronghold_stats.settings import load_settings, save_settings
from stronghold_stats.skland import (
    GarrisonResourceCatalog,
    SklandClient,
    SklandError,
    load_sync_credentials,
    apply_elite_equips,
    parse_skland_career,
    save_credentials,
    sync_records_to_db,
)
from stronghold_stats.storage import MatchDatabase

WEB_DIR = Path(__file__).resolve().parent / "web"


def _mask_cred(cred: str) -> str:
    clean = (cred or "").strip()
    if not clean:
        return ""
    if len(clean) <= 8:
        return "••••"
    return f"{clean[:4]}••••{clean[-4:]}"


class StatsApi:
    """Bridge methods exposed to the WebView2 frontend via window.pywebview.api."""

    def __init__(
        self,
        db: MatchDatabase,
        *,
        auth_file: Path | None = None,
        cache_file: Path | None = None,
        settings_file: Path | None = None,
    ) -> None:
        self.db = db
        self._recording = RecordingSession(db.db_path.parent / "captures")
        self._capture_lock = threading.RLock()
        self._background = None  # BackgroundRecorder, set by launch_window
        self._window_ctl = None  # WindowController, set by launch_window
        self.auth_file = (
            Path(auth_file) if auth_file is not None else (db.db_path.parent / "skland_auth.json")
        )
        self.cache_file = (
            Path(cache_file)
            if cache_file is not None
            else (db.db_path.parent / "skland_resource_cache.json")
        )
        self.settings_file = (
            Path(settings_file)
            if settings_file is not None
            else (db.db_path.parent / "app_settings.json")
        )

    def list_matches(
        self,
        strategy: str = "",
        mode: str = "",
        include_demo: bool = True,
        difficulty: str = "",
        result: str = "",
        has_rounds_only: bool = False,
    ) -> list[dict[str, Any]]:
        return self.db.list_matches(
            include_demo=bool(include_demo),
            strategy=str(strategy or "").strip() or None,
            mode=str(mode or "").strip() or None,
            difficulty=str(difficulty or "").strip() or None,
            result=str(result or "").strip() or None,
            has_rounds_only=bool(has_rounds_only),
        )

    def get_career(self, season_id: str = "") -> dict[str, Any] | None:
        career = self.db.get_career(season_id=str(season_id or "").strip())
        if career is None:
            return None
        saved = load_sync_credentials(self.auth_file)
        if saved.get("uid"):
            cached_role = (career.get("raw") or {}).get("_skland_role")
            active_role = [str(saved["uid"]), str(saved.get("channel_master_id") or "1")]
            if cached_role and cached_role != active_role:
                return None
            if not cached_role and saved.get("nick_name") and career.get("player_name"):
                if saved["nick_name"] != career["player_name"]:
                    return None
        return {k: v for k, v in career.items() if k != "raw"}

    def get_overview_stats(
        self,
        mode: str = "",
        difficulty: str = "",
        strategy: str = "",
        include_demo: bool = False,
    ) -> dict[str, Any]:
        stats = self.db.compute_overview_stats(
            include_demo=bool(include_demo),
            mode=str(mode or "").strip() or None,
            difficulty=str(difficulty or "").strip() or None,
            strategy=str(strategy or "").strip() or None,
        )
        stats["career"] = self.get_career()
        return stats

    def get_settings(self) -> dict[str, Any]:
        return load_settings(self.settings_file)

    def update_settings(self, patch: dict[str, Any] | None = None) -> dict[str, Any]:
        with self._capture_lock:
            settings = save_settings(self.settings_file, patch)
            if not settings["network_capture_enabled"]:
                self._stop_recording()
            return settings

    def _stop_recording(self, problems: list[str] | None = None):
        with self._capture_lock:
            path = self._recording.stop()
            return import_capture(self.db, path, problems) if path else []

    def _recording_name(self) -> str:
        session = self._recording
        return session.current[1].writer.path.name if session.current else ""

    def network_action(self, action: str, name: str = "") -> dict:
        """Import an earlier recording. Live recording is run by the background recorder."""
        with self._capture_lock:
            session = self._recording
            if action == "import" and name and name != self._recording_name():
                for path in session.directory.glob("*.pcap"):
                    if path.name == name and path.resolve().parent == session.directory.resolve():
                        return {"ids": import_capture(self.db, path)}
            raise ValueError("请选择一个已结束的本地录制文件")

    def get_network_capture_status(self) -> dict[str, Any]:
        status = capture_status()
        status["enabled"] = bool(load_settings(self.settings_file).get("network_capture_enabled"))
        with self._capture_lock:
            session = self._recording
            status["recording"] = bool(session.current)
            status["packets"] = session.current[1].writer.packets if session.current else 0
            status["warning"] = session.warning
            current = self._recording_name()
            status["files"] = sorted(
                (p.name for p in session.directory.glob("*.pcap") if p.name != current),
                reverse=True,
            )
        status["background"] = self._background.status() if self._background else {}
        return status

    def latest_match_marker(self) -> tuple[str, str]:
        """(change marker, newest real match id): cheap enough to poll."""
        with self.db._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*), MAX(rowid) FROM matches WHERE is_demo = 0"
            ).fetchone()
            latest = conn.execute(
                "SELECT match_id FROM matches WHERE is_demo = 0 ORDER BY rowid DESC LIMIT 1"
            ).fetchone()
        return f"{row[0]}:{row[1]}", (latest[0] if latest else "")

    def get_app_info(self) -> dict[str, Any]:
        """Which build this is; the lite build has no screenshot recognition."""
        return {"edition": edition(), "screenshot_available": screenshot_available()}

    def get_auto_record_status(self) -> dict[str, Any]:
        """What the background recorder is doing, plus a cheap db change marker."""
        status: dict[str, Any] = (
            self._background.status() if self._background else {"active": "", "import_seq": 0}
        )
        status["db_marker"], status["latest_match_id"] = self.latest_match_marker()
        status["tray_available"] = bool(self._window_ctl and self._window_ctl.tray_available())
        return status

    def close_choice(self, choice: str, remember: bool = False) -> dict[str, Any]:
        """Answer from the in-page close prompt: "tray", "exit" or "cancel"."""
        choice = str(choice or "")
        if remember and choice in ("tray", "exit"):
            save_settings(self.settings_file, {"close_behavior": choice})
        if self._window_ctl and choice in ("tray", "exit"):
            threading.Thread(
                target=self._window_ctl._logged(self._window_ctl.choose), args=(choice,), daemon=True
            ).start()
        return {"ok": True}

    def get_skland_status(self) -> dict[str, Any]:
        saved = load_sync_credentials(self.auth_file)
        active_cred = str(saved.get("cred") or "").strip()
        source = saved["source"]
        career = self.get_career()
        return {
            "configured": bool(active_cred),
            "source": source,
            "has_file_cred": source == "file",
            "cred_masked": _mask_cred(active_cred),
            "uid": str(saved.get("uid") or ""),
            "nick_name": str(saved.get("nick_name") or (career.get("player_name") if career else "") or ""),
            "channel_name": str(saved.get("channel_name") or ""),
            "channel_master_id": str(saved.get("channel_master_id") or "1") if saved.get("uid") else "",
            "career_updated_at": str(career.get("updated_at") or "") if career else "",
        }

    def _skland_credentials(self, cred: str = "") -> dict[str, Any]:
        clean = str(cred or "").strip()
        saved = load_sync_credentials(self.auth_file)
        return {"cred": clean} if clean and clean != saved.get("cred") else saved

    def list_skland_roles(self, cred: str = "") -> dict[str, Any]:
        saved = self._skland_credentials(cred)
        if not saved.get("cred"):
            return {"ok": False, "error": "请先输入森空岛 cred 凭证"}
        try:
            client = SklandClient(saved["cred"], device_id=str(saved.get("device_id") or ""))
            return {"ok": True, "roles": client.get_arknights_binding()["roles"]}
        except (SklandError, OSError) as exc:
            return {"ok": False, "error": str(exc)}

    def save_skland_credentials(
        self, cred: str, uid: str = "", channel_master_id: str = "",
    ) -> dict[str, Any]:
        saved = self._skland_credentials(cred)
        if not saved.get("cred"):
            return {"ok": False, "error": "请先输入森空岛 cred 凭证"}
        uid = str(uid or "").strip()
        channel_master_id = str(channel_master_id or "").strip()
        if bool(uid) != bool(channel_master_id):
            return {"ok": False, "error": "请选择要同步的明日方舟角色"}
        try:
            device_id = str(saved.get("device_id") or "")
            client = SklandClient(
                saved["cred"], uid=uid, channel_master_id=channel_master_id or "1", device_id=device_id,
            )
            binding = client.get_arknights_binding()
            if not uid and len(binding["roles"]) != 1:
                return {"ok": False, "error": "请选择要同步的明日方舟角色"}
            role = {key: binding[key] for key in ("uid", "nick_name", "channel_name", "channel_master_id")}
            save_credentials(
                self.auth_file,
                cred=saved["cred"],
                device_id=device_id,
                **role,
            )
            return {
                "ok": True,
                "binding": role,
                "status": self.get_skland_status(),
            }
        except (SklandError, OSError) as exc:
            return {"ok": False, "error": str(exc)}

    def clear_skland_credentials(self) -> dict[str, Any]:
        try:
            if self.auth_file.is_file():
                self.auth_file.unlink()
            return {"ok": True, "status": self.get_skland_status()}
        except OSError as exc:
            return {"ok": False, "error": str(exc)}

    def sync_skland(self, season_id: str = "") -> dict[str, Any]:
        saved = load_sync_credentials(self.auth_file)
        cred = str(saved.get("cred") or "").strip()
        if not cred:
            return {
                "ok": False,
                "error": "未配置森空岛凭据，请在「设置」页填入 cred 并验证保存",
            }

        target_season = str(season_id or "").strip()
        try:
            client = SklandClient(
                cred,
                uid=str(saved.get("uid") or ""),
                channel_master_id=str(saved.get("channel_master_id") or "1"),
                device_id=str(saved.get("device_id") or ""),
            )
            binding = client.get_arknights_binding()
            resource_data = client.get_garrison_resource(season_id=target_season)
            catalog = GarrisonResourceCatalog.from_api_data(resource_data)
            catalog.save_cache(self.cache_file)
            if not target_season:
                target_season = catalog.default_season_id

            history_data = client.get_garrison_history(season_id=target_season)
            raw_records = history_data.get("records") if isinstance(history_data, dict) else []
            records = [r for r in (raw_records or []) if isinstance(r, dict)]

            career_updated = False
            try:
                career_data = client.get_garrison_career(season_id=target_season)
                if isinstance(career_data, dict) and career_data.get("career"):
                    career_summary = parse_skland_career(
                        career_data, catalog, season_id=target_season,
                        role=(binding["uid"], binding["channel_master_id"]),
                    )
                    self.db.save_career(career_summary)
                    career_updated = True
                apply_elite_equips(records, career_data)
            except SklandError:
                pass

            res = sync_records_to_db(records, catalog, self.db, season_id=target_season)
            return {
                "ok": True,
                "season_id": res["season_id"],
                "total_records": res["total_records"],
                "merged_local": res["merged_local"],
                "standalone_saved": res["standalone_saved"],
                "career_updated": career_updated,
                "career": self.get_career(res["season_id"]),
            }
        except (SklandError, OSError) as exc:
            return {"ok": False, "error": str(exc)}

    def _get_title_name_map(self) -> dict[str, str]:
        career = self.db.get_career()
        if not career:
            return {}
        title_map: dict[str, str] = {}
        for group_key in ("normal_titles", "special_titles"):
            for entry in career.get(group_key) or []:
                if not isinstance(entry, dict):
                    continue
                tid = str(entry.get("id") or "").strip()
                tname = str(entry.get("name") or "").strip()
                if tid and tname:
                    title_map[tid] = tname
        return title_map

    def get_match_detail(self, match_id: str) -> dict[str, Any] | None:
        match = self.db.get_match(str(match_id))
        if match is None:
            return None
        detail = match.to_dict()
        detail["network"] = self.db.network_report(match.match_id)
        title_map = self._get_title_name_map()
        detail["title_name"] = title_map.get(match.title_id, "") if match.title_id else ""
        return detail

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
    initial_match_id: str = "",
) -> None:
    """Open the standalone post-match review window using Windows WebView2."""
    from stronghold_stats.ui import environment

    log_dir = Path(db_path).parent / "logs"
    if not environment.claim_single_instance(Path(db_path).parent):
        return  # already running: the open copy shows its window instead
    if not environment.require_webview2():
        return
    try:
        _run_window(db_path, snapshots_dir, demo, initial_match_id)
    except Exception:
        environment.report_crash(log_dir)


def _run_window(db_path: Path, snapshots_dir: Path, demo: bool, initial_match_id: str) -> None:
    from stronghold_stats.ui.environment import prepare_dotnet_bridge

    prepare_dotnet_bridge()
    import webview

    db = MatchDatabase(db_path=db_path, snapshots_dir=snapshots_dir)
    db.init_db()
    if demo:
        db.ensure_demo_data()

    api = StatsApi(db)
    from stronghold_stats.ui.background import BackgroundRecorder
    from stronghold_stats.ui.tray import WindowController

    api._window_ctl = WindowController(api)
    api._background = BackgroundRecorder(api, on_new_match=api._window_ctl.on_new_match)
    index_html = WEB_DIR / "index.html"
    if not index_html.is_file():
        raise FileNotFoundError(f"Frontend entry not found: {index_html}")

    url = index_html.as_uri()
    if initial_match_id:
        url = f"{url}#/matches/{quote(str(initial_match_id), safe='')}"

    window = webview.create_window(
        title="卫戍协议 · 赛后复盘统计",
        url=url,
        js_api=api,
        width=1380,
        height=860,
        min_size=(1080, 700),
        background_color="#0b0f15",
    )
    api._window_ctl.attach(window)
    try:
        webview.start(gui="edgechromium", func=api._background.start)
    finally:
        api._window_ctl.quitting = True
        api._window_ctl._stop_tray()
        api._background.stop()
