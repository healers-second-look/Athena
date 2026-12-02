#!/usr/bin/env python3
"""Generate Athena launcher / adaptive icons (no extra npm deps)."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
RES = ROOT / "android" / "app" / "src" / "main" / "res"
SAGE = (107, 127, 106)
SAGE_DARK = (79, 95, 78)
PARCHMENT = (247, 243, 234)


def leaf_glyph(draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int]) -> None:
    x0, y0, x1, y1 = box
    cx = (x0 + x1) // 2
    draw.ellipse((x0, y0, x1, y1), fill=SAGE)
    draw.arc(
        (x0 + 8, y0 + 10, x1 - 6, y1 - 8), 200, 340, fill=PARCHMENT, width=max(2, (x1 - x0) // 14)
    )
    draw.line((cx - 4, y1 - 12, cx + 2, y0 + 14), fill=PARCHMENT, width=max(2, (x1 - x0) // 20))


def icon(size: int) -> Image.Image:
    img = Image.new("RGBA", (size, size), PARCHMENT + (255,))
    draw = ImageDraw.Draw(img)
    pad = size // 8
    leaf_glyph(draw, (pad, pad, size - pad, size - pad))
    return img


def splash(size: tuple[int, int]) -> Image.Image:
    w, h = size
    img = Image.new("RGBA", (w, h), PARCHMENT + (255,))
    draw = ImageDraw.Draw(img)
    side = min(w, h) // 4
    x0 = (w - side) // 2
    y0 = (h - side) // 2 - h // 16
    leaf_glyph(draw, (x0, y0, x0 + side, y0 + side))
    return img


def write_png(path: Path, im: Image.Image) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path, format="PNG")


def main() -> None:
    densities = {
        "mdpi": 48,
        "hdpi": 72,
        "xhdpi": 96,
        "xxhdpi": 144,
        "xxxhdpi": 192,
    }
    for name, px in densities.items():
        write_png(RES / f"mipmap-{name}" / "ic_launcher.png", icon(px))
        write_png(RES / f"mipmap-{name}" / "ic_launcher_round.png", icon(px))
        write_png(RES / f"mipmap-{name}" / "ic_launcher_foreground.png", icon(px))

    write_png(RES / "drawable" / "splash.png", splash((1080, 1920)))
    write_png(RES / "drawable-port-mdpi" / "splash.png", splash((320, 480)))
    write_png(RES / "drawable-port-hdpi" / "splash.png", splash((480, 800)))
    write_png(RES / "drawable-port-xhdpi" / "splash.png", splash((720, 1280)))
    write_png(RES / "drawable-port-xxhdpi" / "splash.png", splash((1080, 1920)))
    write_png(RES / "drawable-port-xxxhdpi" / "splash.png", splash((1440, 2560)))
    print("icons ok")


if __name__ == "__main__":
    main()
