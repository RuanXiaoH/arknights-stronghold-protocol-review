"""Re-encode the downloaded game images as WebP and point manifest.js at them.

PNG keeps every pixel exactly and barely shrinks in a zip; WebP at quality 85
looks the same at the sizes the UI shows them and is several times smaller.
fetch_assets.py runs this after downloading; it can also be run on its own:

    .venv\\Scripts\\python tools\\compress_assets.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
GAME = ROOT / "src" / "stronghold_stats" / "ui" / "web" / "assets" / "game"
QUALITY = 85


def convert(path: Path) -> Path:
    out = path.with_suffix(".webp")
    with Image.open(path) as im:
        im.load()
        if im.mode not in ("RGB", "RGBA"):
            im = im.convert("RGBA" if "A" in im.getbands() or "transparency" in im.info else "RGB")
        im.save(out, "WEBP", quality=QUALITY, method=6)
    path.unlink()
    return out


def compress(game_dir: Path = GAME) -> tuple[int, int, int]:
    """Convert every PNG/JPG under game_dir; returns (files, bytes before, bytes after)."""
    count = before = after = 0
    for path in sorted(game_dir.rglob("*")):
        if path.suffix.lower() not in (".png", ".jpg", ".jpeg"):
            continue
        before += path.stat().st_size
        out = convert(path)
        after += out.stat().st_size
        count += 1
    manifest = game_dir / "manifest.js"
    if manifest.exists():
        text = manifest.read_text(encoding="utf-8")
        text = re.sub(r'("assets/game/[^"]+)\.(?:png|jpe?g)"', r'\1.webp"', text)
        manifest.write_text(text, encoding="utf-8")
    return count, before, after


def main() -> int:
    count, before, after = compress()
    print(f"{count} 张图片转为 WebP：{before / 1e6:.1f} MB -> {after / 1e6:.1f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
