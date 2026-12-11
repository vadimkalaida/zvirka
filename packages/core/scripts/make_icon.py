"""Draw the two app icons.

«Звірка»: a green tick inside a magnifying glass. «Рукопис»: a page with handwritten lines and a
pen — same colours, different at a glance on the desktop.

Usage:  uv run python packages/core/scripts/make_icon.py

Writes, for each program (passport → zvirka.*, handwriting → rukopys.*):
  packages/<program>/src/<package>/ui/assets/icon.png  (512 px, window/taskbar icon at runtime)
  packages/<program>/packaging/<name>.ico              (Windows: 16..256 px, .exe and installer)
  packages/<program>/packaging/<name>.icns             (macOS app bundle)
Drawn at 4x and downsampled for smooth edges; shapes are thick so the 16 px size stays legible.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

PACKAGES = Path(__file__).resolve().parents[2]
BLUE = (47, 111, 223, 255)  # app accent (#2f6fdf)
BLUE_DARK = (31, 74, 160, 255)
GREEN = (30, 158, 74, 255)
LENS = (234, 243, 255, 255)
HANDLE = (100, 111, 133, 255)  # mid slate: visible on light AND dark taskbars
PAGE = (255, 255, 255, 255)
INK = (47, 111, 223, 255)
PEN = (242, 153, 0, 255)  # amber pen body
PEN_TIP = (60, 66, 80, 255)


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


def draw_rukopys(size: int = 1024, scale: int = 4) -> Image.Image:
    s = size * scale
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    u = s / 100

    # page with a thick blue border
    d.rounded_rectangle([12 * u, 6 * u, 74 * u, 94 * u], radius=7 * u, fill=BLUE)
    d.rounded_rectangle([19 * u, 13 * u, 67 * u, 87 * u], radius=3 * u, fill=PAGE)
    # handwritten lines (wavy, thick enough for 16 px)
    for i, (x1, y) in enumerate(((60, 28), (60, 42), (52, 56), (44, 70))):
        pts = [(25 * u + k * u, y * u + (2.2 * u if (k // 6) % 2 else -2.2 * u))
               for k in range(0, int(x1 - 25) + 1, 6)]  # fmt: skip
        d.line(pts, fill=INK if i < 3 else BLUE_DARK, width=int(5 * u), joint="curve")

    # pen across the lower right corner
    d.line([(90 * u, 40 * u), (60 * u, 82 * u)], fill=PEN, width=int(13 * u))
    d.line([(90 * u, 40 * u), (85 * u, 47 * u)], fill=BLUE_DARK, width=int(13 * u))  # cap
    tip = [(60 * u - 5.5 * u, 82 * u - 3.5 * u), (60 * u + 5 * u, 82 * u + 4 * u), (53 * u, 93 * u)]
    d.polygon(tip, fill=PEN_TIP)

    return img.resize((size, size), Image.Resampling.LANCZOS)


ICO_SIZES = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]


def _write(big: Image.Image, program: str, package: str, name: str) -> None:
    assets = PACKAGES / program / "src" / package / "ui" / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    big.resize((512, 512), Image.Resampling.LANCZOS).save(assets / "icon.png")
    big.save(PACKAGES / program / "packaging" / f"{name}.ico", sizes=ICO_SIZES)
    big.save(PACKAGES / program / "packaging" / f"{name}.icns")
    print(f"wrote {package} icon.png, {name}.ico, {name}.icns")


def main() -> None:
    _write(draw(1024), "passport", "passcheck", "zvirka")
    _write(draw_rukopys(1024), "handwriting", "rukopys", "rukopys")


if __name__ == "__main__":
    main()
