"""Unit tests for tools/fetch_assets.py asset downloader and manifest generator."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load_fetch_assets_module():
    script_path = ROOT / "tools" / "fetch_assets.py"
    spec = importlib.util.spec_from_file_location("fetch_assets", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_fetch_assets_builds_manifest_skips_existing_and_records_failures(tmp_path: Path):
    mod = _load_fetch_assets_module()

    mini_cache = {
        "chars": [
            {
                "charId": "char_127_estell",
                "name": "艾丝黛尔",
                "avatarUrl": "https://cdn.example/chars/estell.png",
                "halfBodyUrl": "https://cdn.example/portraits/estell.png",
                "shopLevel": 1,
            },
            {
                "charId": "char_002_amiya",
                "name": "阿米娅",
                "avatarUrl": "https://cdn.example/chars/amiya.png",
                "halfBodyUrl": "https://cdn.example/portraits/amiya.png",
                "shopLevel": 5,
            },
        ],
        "bonds": [
            {
                "bondId": "yanShip",
                "bondType": 1,
                "name": "炎",
                "iconUrl": "https://cdn.example/bonds/yan.png",
                "activeCount": 3,
                "effect": "【炎】干员<@ba.vup>攻击力</>提升",
            }
        ],
        "strategies": [
            {
                "strategyId": "band_amiya",
                "name": "众志合一",
                "iconUrl": "https://cdn.example/strategies/band_amiya.png",
                "initiatorName": "阿米娅",
                "initiatorIconUrl": "https://cdn.example/strategies/band_amiya.png",
                "effect": "【众志合一】\\n<@autochess.dgreen>被动效果</>：提升攻击力",
                "hp": 25,
            }
        ],
        "items": [
            {
                "itemId": "chess_item_1_01_e_a",
                "name": "维式重锤",
                "iconUrl": "https://cdn.example/items/hammer.png",
                "effectDesc": "攻击力<@ba.vup>+15%</>",
                "shopLevel": 1,
            }
        ],
        "seasons": [{"seasonId": "act3autochess", "name": "规程"}],
        "richText": {
            "ba.vup": "<color=#0098DC>{0}</color>",
            "autochess.dgreen": "<color=#40B196>{0}</color>",
            "ba.pn": "<i>{0}</i>",
        },
        "image": [
            {
                "seasonId": "act3autochess",
                "backgroundPc": "https://cdn.example/season/bg.jpg",
                "logoPc": "https://cdn.example/season/logo.png",
                "iconPc": "https://cdn.example/season/icon.png",
            }
        ],
    }

    cache_file = tmp_path / "skland_resource_cache.json"
    cache_file.write_text(json.dumps(mini_cache, ensure_ascii=False), encoding="utf-8")
    out_dir = tmp_path / "assets" / "game"

    # Pre-create one file to ensure existing files are skipped
    existing_file = out_dir / "chars" / "char_127_estell.png"
    existing_file.parent.mkdir(parents=True, exist_ok=True)
    existing_file.write_bytes(b"EXISTING_PNG")

    downloaded_urls: list[str] = []

    def fake_downloader(url: str, dest: Path) -> None:
        if "hammer.png" in url:
            raise OSError("Simulated network failure")
        downloaded_urls.append(url)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"PNG_DATA")

    res = mod.fetch_assets(
        cache_path=cache_file,
        out_dir=out_dir,
        downloader=fake_downloader,
        workers=1,
    )

    assert res["skipped"] == 1
    assert existing_file.read_bytes() == b"EXISTING_PNG"
    assert len(res["failed"]) == 1
    assert res["failed"][0]["path"] == "items/chess_item_1_01_e_a.png"
    assert res["downloaded"] == res["total"] - 2

    manifest_file = out_dir / "manifest.js"
    assert manifest_file.is_file()
    raw_js = manifest_file.read_text(encoding="utf-8")
    prefix = "window.GAME_ASSETS = "
    start = raw_js.index(prefix) + len(prefix)
    end = raw_js.rindex(";")
    manifest = json.loads(raw_js[start:end])

    assert manifest["chars"]["char_127_estell"]["name"] == "艾丝黛尔"
    assert manifest["chars"]["char_127_estell"]["avatar"] == "assets/game/chars/char_127_estell.png"
    assert manifest["chars"]["char_127_estell"]["portrait"] == "assets/game/portraits/char_127_estell.png"
    assert manifest["chars"]["char_127_estell"]["remote"] == "https://cdn.example/chars/estell.png"
    assert manifest["charByName"]["艾丝黛尔"] == "char_127_estell"

    assert manifest["bonds"]["炎"]["id"] == "yanShip"
    assert manifest["bonds"]["炎"]["icon"] == "assets/game/bonds/yanShip.png"
    assert manifest["bonds"]["炎"]["activeCount"] == 3
    assert "攻击力" in manifest["bonds"]["炎"]["effect"]

    assert manifest["strategies"]["众志合一"]["id"] == "band_amiya"
    assert manifest["strategies"]["众志合一"]["icon"] == "assets/game/strategies/band_amiya.png"
    assert manifest["strategies"]["众志合一"]["initiator"] == "阿米娅"
    # Matched initiator character avatar when initiatorIconUrl equals strategy iconUrl
    assert manifest["strategies"]["众志合一"]["initiatorIcon"] == "assets/game/chars/char_002_amiya.png"
    assert manifest["strategies"]["众志合一"]["hp"] == 25

    assert manifest["items"]["维式重锤"]["id"] == "chess_item_1_01_e_a"
    assert manifest["items"]["维式重锤"]["shopLevel"] == 1

    assert manifest["season"]["name"] == "规程"
    assert manifest["season"]["background"] == "assets/game/season/background.jpg"
    assert manifest["season"]["logo"] == "assets/game/season/logo.png"
    assert manifest["season"]["icon"] == "assets/game/season/icon.png"

    assert manifest["richText"]["ba.vup"] == "#0098DC"
    assert manifest["richText"]["autochess.dgreen"] == "#40B196"
    assert "ba.pn" not in manifest["richText"]


def test_compress_assets_converts_and_rewrites_manifest(tmp_path: Path):
    from PIL import Image

    script = Path(__file__).resolve().parents[1] / "tools" / "compress_assets.py"
    spec = importlib.util.spec_from_file_location("compress_assets", script)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    (tmp_path / "chars").mkdir()
    Image.new("RGBA", (40, 40), (255, 0, 0, 128)).save(tmp_path / "chars" / "a.png")
    (tmp_path / "manifest.js").write_text('window.GAME_ASSETS = {"a": "assets/game/chars/a.png", '
                                          '"r": "https://x/y.png"};', encoding="utf-8")
    count, _, _ = mod.compress(tmp_path)
    assert count == 1 and not (tmp_path / "chars" / "a.png").exists()
    assert Image.open(tmp_path / "chars" / "a.webp").mode == "RGBA"
    text = (tmp_path / "manifest.js").read_text(encoding="utf-8")
    assert '"assets/game/chars/a.webp"' in text and '"https://x/y.png"' in text
