"""Draw the app icon: the 卫 brand mark from the top-left of the UI.

Yellow square with a cut bottom-right corner and a black 卫, as in
`.brand-mark` (web/css/match.css). Writes:

    src/stronghold_stats/ui/web/assets/brand/app_icon.png   (tray icon, 256 px)
    packaging/icon.ico                                       (exe icon, 16-256 px)

Run:  .venv\\Scripts\\python packaging\\make_icon.py
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
PNG_OUT = ROOT / "src" / "stronghold_stats" / "ui" / "web" / "assets" / "brand" / "app_icon.png"
ICO_OUT = ROOT / "packaging" / "icon.ico"

ACCENT = (255, 204, 0, 255)  # --accent
INK = (17, 17, 17, 255)  # --accent-ink
FONT = Path("C:/Windows/Fonts/msyhbd.ttc")  # Microsoft YaHei Bold, as in the UI fallback
CUT = 7 / 32  # chamfer of the 32 px brand mark
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def draw(size: int) -> Image.Image:
    # Draw large and scale down so small sizes stay smooth.
    scale = 8 if size < 64 else 2
    n = size * scale
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cut = round(n * CUT)
    d.polygon([(0, 0), (n, 0), (n, n - cut), (n - cut, n), (0, n)], fill=ACCENT)
    font = ImageFont.truetype(str(FONT), round(n * 0.62))
    box = d.textbbox((0, 0), "卫", font=font)
    w, h = box[2] - box[0], box[3] - box[1]
    d.text(((n - w) / 2 - box[0], (n - h) / 2 - box[1]), "卫", font=font, fill=INK)
    return img.resize((size, size), Image.LANCZOS)


def main() -> None:
    PNG_OUT.parent.mkdir(parents=True, exist_ok=True)
    draw(256).save(PNG_OUT)
    frames = [draw(s) for s in SIZES]
    frames[-1].save(ICO_OUT, sizes=[(s, s) for s in SIZES], append_images=frames[:-1])
    print(f"wrote {PNG_OUT}\nwrote {ICO_OUT}")


if __name__ == "__main__":
    main()
