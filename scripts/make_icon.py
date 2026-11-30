"""Draw the «Звірка» app icon: a green tick inside a magnifying glass.

Usage:  uv run python scripts/make_icon.py

Writes:
  src/passcheck/ui/assets/icon.png   (512 px, window/taskbar icon at runtime)
  packaging/zvirka.ico               (Windows: 16..256 px, used for the .exe and installer)
  packaging/zvirka.icns              (macOS app bundle)
Drawn at 4x and downsampled for smooth edges; shapes are thick so the 16 px size stays legible.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
BLUE = (47, 111, 223, 255)  # app accent (#2f6fdf)
BLUE_DARK = (31, 74, 160, 255)
GREEN = (30, 158, 74, 255)
LENS = (234, 243, 255, 255)
HANDLE = (100, 111, 133, 255)  # mid slate: visible on light AND dark taskbars


def draw(size: int = 1024, scale: int = 4) -> Image.Image:
    s = size * scale
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    u = s / 100  # work in a 100x100 grid

    # handle (drawn first, the rim covers its inner end)
    d.line([(60 * u, 60 * u), (88 * u, 88 * u)], fill=HANDLE, width=int(15 * u))
    for cx, cy in ((88, 88),):  # rounded end cap
        r = 7.5 * u
        d.ellipse([cx * u - r, cy * u - r, cx * u + r, cy * u + r], fill=HANDLE)
    # metal collar between rim and handle
    d.line([(58 * u, 58 * u), (65 * u, 65 * u)], fill=BLUE_DARK, width=int(17 * u))

    # lens with a thick rim
    cx, cy, r_out, rim = 40 * u, 40 * u, 33 * u, 8.5 * u
    d.ellipse([cx - r_out, cy - r_out, cx + r_out, cy + r_out], fill=BLUE)
    r_in = r_out - rim
    d.ellipse([cx - r_in, cy - r_in, cx + r_in, cy + r_in], fill=LENS)
    # glass highlight
    hr = r_in * 0.78
    d.arc([cx - hr, cy - hr, cx + hr, cy + hr], start=200, end=250, fill=(255, 255, 255, 255),
          width=int(3.2 * u))  # fmt: skip

    # tick inside the lens
    pts = [(25 * u, 41 * u), (36 * u, 52 * u), (56 * u, 29 * u)]
    w = int(9 * u)
    d.line(pts, fill=GREEN, width=w, joint="curve")
    for x, y in (pts[0], pts[-1]):  # rounded tick ends
        d.ellipse([x - w / 2, y - w / 2, x + w / 2, y + w / 2], fill=GREEN)

    return img.resize((size, size), Image.Resampling.LANCZOS)


def main() -> None:
    big = draw(1024)
    assets = ROOT / "src" / "passcheck" / "ui" / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    big.resize((512, 512), Image.Resampling.LANCZOS).save(assets / "icon.png")
    big.save(
        ROOT / "packaging" / "zvirka.ico",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    big.save(ROOT / "packaging" / "zvirka.icns")
    print("wrote icon.png, zvirka.ico, zvirka.icns")


if __name__ == "__main__":
    main()
