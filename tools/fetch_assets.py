"""Download Stronghold Protocol official game icons from Skland resource cache and generate manifest.js.

Usage:
    .venv\\Scripts\\python.exe tools\\fetch_assets.py
    .venv\\Scripts\\python.exe tools\\fetch_assets.py --cache data\\skland_resource_cache.json --workers 8
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CACHE = ROOT / "data" / "skland_resource_cache.json"
DEFAULT_OUT_DIR = ROOT / "src" / "stronghold_stats" / "ui" / "web" / "assets" / "game"
WEB_REL_PREFIX = "assets/game"

DownloaderFn = Callable[[str, Path], None]

_SAFE_ID_RE = re.compile(r"[^A-Za-z0-9._-]+")
_RICH_COLOR_RE = re.compile(r"<color=(#[0-9A-Fa-f]{3,8})>", re.IGNORECASE)


def _configure_stdio() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def _safe_id(raw: str, fallback: str = "item") -> str:
    cleaned = _SAFE_ID_RE.sub("_", str(raw or "").strip()).strip("._")
    return cleaned or fallback


def _url_ext(url: str, default: str = ".png") -> str:
    parsed = urllib.parse.urlparse(url)
    suffix = Path(parsed.path).suffix.lower()
    if suffix in (".png", ".jpg", ".jpeg", ".webp"):
        return suffix
    return default


def default_download(url: str, dest: Path, timeout: float = 20.0) -> None:
    """Download a single URL to dest atomically using a temporary .part file."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            ),
            "Referer": "https://www.skland.com/",
        },
    )
    tmp = dest.with_suffix(dest.suffix + ".part")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read()
        if not data:
            raise ValueError(f"Empty response body for {url}")
        tmp.write_bytes(data)
        tmp.replace(dest)
    except Exception:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
        raise


# Boss name (as mapped from Skland bossId) -> enemy handbook id. Skland has no boss icons,
# so these come from the community game resource mirror on GitHub.
BOSS_ENEMIES: dict[str, str] = {
    "假想敌：胄": "enemy_9013_acstmk",
    "假想敌：铳": "enemy_9017_achunt",
    "假想敌：管": "enemy_9021_acduml",
    "盐风主教昆图斯": "enemy_1521_dslily",
    "卢西恩，“猩红血钻”": "enemy_2016_csphtm",
    "阿利斯泰尔，帝国余晖": "enemy_9032_aclionk",
    "“萨米的意志”": "enemy_9033_acdeer",
    "假想敌：械": "enemy_9029_acfnc",
    "假想敌：茧": "enemy_9035_acspider",
    "假想敌：鳍": "enemy_9037_aceel",
    "矩兽": "enemy_2124_dyjsfg",
}
BOSS_ICON_URL = "https://raw.githubusercontent.com/yuanyan3060/ArknightsGameResource/main/enemy/{}.png"

# Reserve operators can show up in the shop but are missing from the Skland character list.
RESERVE_CHARS: dict[str, str] = {
    "char_600_cpione": "预备干员-先锋",
    "char_601_cguard": "预备干员-近卫",
    "char_602_cdfend": "预备干员-重装",
    "char_603_csnipe": "预备干员-狙击",
    "char_604_ccast": "预备干员-术师",
    "char_605_cmedic": "预备干员-医疗",
    "char_606_csuppo": "预备干员-辅助",
    "char_607_cspec": "预备干员-特种",
}
CHAR_AVATAR_URL = "https://raw.githubusercontent.com/yuanyan3060/ArknightsGameResource/main/avatar/{}.png"


def build_asset_plan(
    cache_data: dict[str, Any],
    *,
    include_portraits: bool = True,
) -> tuple[dict[str, Any], list[tuple[str, str]]]:
    """Build manifest structure and deduplicated list of (url, rel_path) download tasks.

    rel_path is relative to assets/game/, e.g. 'chars/char_127_estell.png'.
    Manifest paths are relative to web/, e.g. 'assets/game/chars/char_127_estell.png'.
    """
    tasks_by_rel: dict[str, str] = {}

    def queue(url: str, rel_subpath: str) -> str:
        url = str(url or "").strip()
        if not url:
            return ""
        tasks_by_rel.setdefault(rel_subpath, url)
        return f"{WEB_REL_PREFIX}/{rel_subpath}"

    chars_map: dict[str, dict[str, Any]] = {}
    char_by_name: dict[str, str] = {}
    for ch in cache_data.get("chars") or []:
        if not isinstance(ch, dict):
            continue
        cid = str(ch.get("charId") or "").strip()
        name = str(ch.get("name") or "").strip()
        if not cid:
            continue
        safe = _safe_id(cid, "char")
        avatar_url = str(ch.get("avatarUrl") or "").strip()
        portrait_url = str(ch.get("halfBodyUrl") or "").strip()
        avatar_rel = queue(avatar_url, f"chars/{safe}.png") if avatar_url else ""
        portrait_rel = (
            queue(portrait_url, f"portraits/{safe}.png")
            if (include_portraits and portrait_url)
            else ""
        )
        chars_map[cid] = {
            "name": name or cid,
            "avatar": avatar_rel,
            "portrait": portrait_rel,
            "remote": avatar_url,
            "portraitRemote": portrait_url,
            "shopLevel": int(ch.get("shopLevel") or 0),
        }
        if name and name not in char_by_name:
            char_by_name[name] = cid

    for cid, name in RESERVE_CHARS.items():
        if cid in chars_map:
            continue
        url = CHAR_AVATAR_URL.format(cid)
        chars_map[cid] = {
            "name": name, "avatar": queue(url, f"chars/{cid}.png"), "portrait": "",
            "remote": url, "portraitRemote": "", "shopLevel": 0,
        }
        char_by_name.setdefault(name, cid)

    bonds_map: dict[str, dict[str, Any]] = {}
    for b in cache_data.get("bonds") or []:
        if not isinstance(b, dict):
            continue
        bid = str(b.get("bondId") or "").strip()
        name = str(b.get("name") or "").strip()
        if not name:
            continue
        safe = _safe_id(bid or name, "bond")
        icon_url = str(b.get("iconUrl") or "").strip()
        icon_rel = queue(icon_url, f"bonds/{safe}.png") if icon_url else ""
        bonds_map[name] = {
            "id": bid,
            "icon": icon_rel,
            "remote": icon_url,
            "activeCount": int(b.get("activeCount") or 0),
            "bondType": int(b.get("bondType") or 0),
            "effect": str(b.get("effect") or ""),
        }

    strategies_map: dict[str, dict[str, Any]] = {}
    for s in cache_data.get("strategies") or []:
        if not isinstance(s, dict):
            continue
        sid = str(s.get("strategyId") or "").strip()
        name = str(s.get("name") or "").strip()
        if not name:
            continue
        safe = _safe_id(sid or name, "strategy")
        icon_url = str(s.get("iconUrl") or "").strip()
        init_name = str(s.get("initiatorName") or "").strip()
        init_url = str(s.get("initiatorIconUrl") or "").strip()
        icon_rel = queue(icon_url, f"strategies/{safe}.png") if icon_url else ""

        # Resolve initiator avatar: prefer distinct initiatorIconUrl, else matched operator avatar
        init_rel = ""
        init_remote = ""
        if init_url and init_url != icon_url:
            init_rel = queue(init_url, f"strategies/{safe}_initiator.png")
            init_remote = init_url
        elif init_name and init_name in char_by_name:
            matched_char = chars_map.get(char_by_name[init_name])
            if matched_char:
                init_rel = matched_char.get("avatar", "")
                init_remote = matched_char.get("remote", "")

        strategies_map[name] = {
            "id": sid,
            "icon": icon_rel,
            "remote": icon_url,
            "initiator": init_name,
            "initiatorIcon": init_rel,
            "initiatorRemote": init_remote,
            "effect": str(s.get("effect") or ""),
            "hp": int(s.get("hp") or 0),
        }

    items_map: dict[str, dict[str, Any]] = {}
    for it in cache_data.get("items") or []:
        if not isinstance(it, dict):
            continue
        iid = str(it.get("itemId") or "").strip()
        name = str(it.get("name") or "").strip()
        if not name:
            continue
        safe = _safe_id(iid or name, "item")
        icon_url = str(it.get("iconUrl") or "").strip()
        icon_rel = queue(icon_url, f"items/{safe}.png") if icon_url else ""
        items_map[name] = {
            "id": iid,
            "icon": icon_rel,
            "remote": icon_url,
            "effect": str(it.get("effectDesc") or it.get("effect") or ""),
            "shopLevel": int(it.get("shopLevel") or 0),
        }

    season_info: dict[str, Any] = {
        "background": "",
        "backgroundRemote": "",
        "logo": "",
        "logoRemote": "",
        "icon": "",
        "iconRemote": "",
        "name": "",
    }
    seasons = cache_data.get("seasons") or []
    if seasons and isinstance(seasons[0], dict):
        season_info["name"] = str(seasons[0].get("name") or "")
    images = cache_data.get("image") or []
    if images and isinstance(images[0], dict):
        img0 = images[0]
        bg_url = str(img0.get("backgroundPc") or "").strip()
        logo_url = str(img0.get("logoPc") or "").strip()
        icon_url = str(img0.get("iconPc") or "").strip()
        if bg_url:
            season_info["background"] = queue(bg_url, f"season/background{_url_ext(bg_url, '.png')}")
            season_info["backgroundRemote"] = bg_url
        if logo_url:
            season_info["logo"] = queue(logo_url, f"season/logo{_url_ext(logo_url, '.png')}")
            season_info["logoRemote"] = logo_url
        if icon_url:
            season_info["icon"] = queue(icon_url, f"season/icon{_url_ext(icon_url, '.png')}")
            season_info["iconRemote"] = icon_url

    rich_text_map: dict[str, str] = {}
    raw_rich = cache_data.get("richText")
    if isinstance(raw_rich, dict):
        for rkey, rval in raw_rich.items():
            if not isinstance(rval, str):
                continue
            m = _RICH_COLOR_RE.search(rval)
            if m:
                rich_text_map[str(rkey)] = m.group(1)

    bosses_map = {}
    for name, enemy_id in BOSS_ENEMIES.items():
        url = BOSS_ICON_URL.format(enemy_id)
        bosses_map[name] = {"id": enemy_id, "icon": queue(url, f"bosses/{enemy_id}.png"), "remote": url}

    manifest = {
        "chars": chars_map,
        "charByName": char_by_name,
        "bonds": bonds_map,
        "strategies": strategies_map,
        "items": items_map,
        "season": season_info,
        "bosses": bosses_map,
        "richText": rich_text_map,
    }
    tasks = [(url, rel) for rel, url in tasks_by_rel.items()]
    return manifest, tasks


def write_manifest_js(manifest: dict[str, Any], dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(manifest, ensure_ascii=False, separators=(",", ":"))
    content = (
        "// Auto-generated by tools/fetch_assets.py — do not edit manually.\n"
        f"window.GAME_ASSETS = {payload};\n"
    )
    dest.write_text(content, encoding="utf-8")


def fetch_assets(
    cache_path: Path = DEFAULT_CACHE,
    out_dir: Path = DEFAULT_OUT_DIR,
    *,
    downloader: DownloaderFn | None = None,
    workers: int = 8,
    force: bool = False,
    include_portraits: bool = True,
) -> dict[str, Any]:
    """Download all game assets from cache_path into out_dir and write manifest.js."""
    if not cache_path.is_file():
        raise FileNotFoundError(f"Resource cache not found: {cache_path}")

    cache_data = json.loads(cache_path.read_text(encoding="utf-8"))
    manifest, tasks = build_asset_plan(cache_data, include_portraits=include_portraits)

    out_dir.mkdir(parents=True, exist_ok=True)
    for sub in ("chars", "portraits", "bonds", "strategies", "items", "season", "bosses"):
        (out_dir / sub).mkdir(parents=True, exist_ok=True)

    dl = downloader or default_download
    downloaded = 0
    skipped = 0
    failed: list[dict[str, str]] = []

    pending: list[tuple[str, str, Path]] = []
    for url, rel in tasks:
        target = out_dir / rel
        done = target if target.is_file() else target.with_suffix(".webp")  # converted earlier
        if not force and done.is_file() and done.stat().st_size > 0:
            skipped += 1
        else:
            pending.append((url, rel, target))

    def _run_one(item: tuple[str, str, Path]) -> tuple[bool, str, str, str]:
        url, rel, target = item
        try:
            dl(url, target)
            return True, rel, url, ""
        except Exception as exc:
            return False, rel, url, str(exc)

    if pending:
        max_workers = max(1, int(workers))
        if max_workers == 1:
            results = [_run_one(item) for item in pending]
        else:
            with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as pool:
                results = list(pool.map(_run_one, pending))
        for ok, rel, url, err in results:
            if ok:
                downloaded += 1
            else:
                failed.append({"path": rel, "url": url, "error": err})

    manifest_path = out_dir / "manifest.js"
    write_manifest_js(manifest, manifest_path)

    return {
        "total": len(tasks),
        "downloaded": downloaded,
        "skipped": skipped,
        "failed": failed,
        "manifest_path": str(manifest_path),
        "manifest": manifest,
    }


def main(argv: list[str] | None = None) -> int:
    _configure_stdio()
    parser = argparse.ArgumentParser(
        description="从 data/skland_resource_cache.json 下载卫戍协议官方素材并生成 manifest.js"
    )
    parser.add_argument("--cache", type=Path, default=DEFAULT_CACHE, help="森空岛资源缓存 JSON 路径")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT_DIR, help="本地素材输出目录")
    parser.add_argument("--workers", type=int, default=8, help="并发下载线程数（默认 8）")
    parser.add_argument("--force", action="store_true", help="强制重新下载已存在文件")
    parser.add_argument(
        "--skip-portraits",
        action="store_true",
        help="跳过干员半身立绘（仅下载头像、盟约、策略、道具与赛季图）",
    )
    args = parser.parse_args(argv)

    try:
        summary = fetch_assets(
            cache_path=args.cache,
            out_dir=args.out,
            workers=args.workers,
            force=args.force,
            include_portraits=not args.skip_portraits,
        )
    except FileNotFoundError as exc:
        print(f"错误：{exc}")
        return 2

    print(
        f"素材同步完成: 共 {summary['total']} 项 | 新下载 {summary['downloaded']} | "
        f"已存在跳过 {summary['skipped']} | 失败 {len(summary['failed'])}"
    )
    print(f"Manifest 已写入: {summary['manifest_path']}")
    # Ship WebP instead of PNG: several times smaller, same look in the UI.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from compress_assets import compress

    count, before, after = compress(Path(summary["manifest_path"]).parent)
    print(f"{count} 张图片转为 WebP：{before / 1e6:.1f} MB -> {after / 1e6:.1f} MB")
    if summary["failed"]:
        print("下载失败清单（不影响界面兜底显示）：")
        for f in summary["failed"][:20]:
            print(f"  - {f['path']}: {f['error']}")
        if len(summary["failed"]) > 20:
            print(f"  ... 其余 {len(summary['failed']) - 20} 项省略")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
