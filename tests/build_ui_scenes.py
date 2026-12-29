"""Draws two of the pictures `fivemforge ui --scene` puts behind a page: python tests/build_ui_scenes.py

beach   white sand and a sky at noon: the brightest a page ever stands on
studio  an even grey room: to judge colours, and for pictures of the page itself
Needs numpy and Pillow, only here. The two streets are older and are kept as they are.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

UI = Path(__file__).resolve().parent.parent / "src/fivemforge/ui"
W, H = 1920, 1080
RNG = np.random.default_rng(7)


def blend(*stops: tuple[float, tuple[int, int, int]]) -> np.ndarray:
    """A column of colours from top to bottom, as a whole picture."""
    y = np.linspace(0, 1, H)
    column = np.stack([np.interp(y, [s[0] for s in stops], [s[1][c] for s in stops]) for c in range(3)], 1)
    return np.repeat(column[:, None], W, 1)


def noise(cell: int, stretch: int = 1) -> np.ndarray:
    """Soft spots of about `cell` pixels, 0 to 1."""
    small = RNG.random((H // cell + 2, W // (cell * stretch) + 2)) * 255
    big = Image.fromarray(small.astype(np.uint8)).resize((W + cell * stretch, H + cell), Image.Resampling.BICUBIC)
    return np.asarray(big, dtype=float)[:H, :W] / 255


def palm(draw: ImageDraw.ImageDraw, x: float, foot: float, tall: float, lean: float, colour: tuple[int, int, int]) -> None:
    t = np.linspace(0, 1, 24)
    trunk = np.stack([x + lean * t**2, foot - tall * t], 1)
    for (x0, y0), (x1, y1), at in zip(trunk[:-1], trunk[1:], t):
        draw.line((x0, y0, x1, y1), fill=colour, width=round(tall * (0.045 - 0.02 * at)))
    top = trunk[-1]
    for angle in np.linspace(-0.35, np.pi + 0.35, 10):
        reach = tall * RNG.uniform(0.34, 0.44)
        s = np.linspace(0, 1, 16)
        leaf = np.stack([top[0] + np.cos(angle) * reach * s, top[1] - np.sin(angle) * reach * 0.6 * s + tall * 0.24 * s**2], 1)
        wide = tall * 0.032 * np.sin(np.pi * np.clip(s * 0.9 + 0.1, 0, 1))
        draw.polygon([*map(tuple, leaf + np.stack([0 * wide, wide], 1)), *map(tuple, (leaf - np.stack([0 * wide, wide], 1))[::-1])], fill=colour)


def beach() -> Image.Image:
    sky = blend((0, (64, 142, 214)), (0.3, (150, 205, 240)), (0.44, (228, 242, 248)), (1, (228, 242, 248)))
    clouds = np.clip((noise(110, 4) * 0.6 + noise(45, 3) * 0.4 - 0.52) * 3.2, 0, 1) * np.clip(1 - np.linspace(0, 2.4, H), 0, 1)[:, None]
    picture = sky + (255 - sky) * (clouds * 0.85)[..., None]
    y, x = np.mgrid[0:H, 0:W].astype(float)

    shore = 0.565 * H + 20 * np.sin(x / 290) + 9 * np.sin(x / 97 + 1)
    sea = blend((0.44, (34, 116, 160)), (0.5, (54, 164, 186)), (0.565, (150, 222, 216)), (1, (150, 222, 216)))
    glitter = np.clip((noise(5, 9) - 0.66) * 4, 0, 1) * np.clip(1 - np.abs(x - W * 0.62) / 700, 0.1, 1)
    sea = sea + (255 - sea) * (glitter * 0.8)[..., None]
    picture = np.where((y > 0.44 * H)[..., None], sea, picture)

    sand = blend((0.5, (236, 218, 184)), (0.62, (250, 238, 212)), (1, (243, 224, 188)))
    grain = (noise(3) - 0.5) * 15 + (noise(28, 3) - 0.5) * 26 * np.linspace(0, 1.4, H)[:, None]
    wet = np.clip(1 - (y - shore) / 34, 0, 1)
    sand = np.clip(sand + grain[..., None], 0, 255) * (1 - 0.2 * wet)[..., None]
    picture = np.where((y > shore)[..., None], sand, picture)
    foam = np.exp(-(((y - shore) / 6.5) ** 2)) * (0.65 + 0.35 * noise(14, 3))
    picture = picture + (255 - picture) * np.clip(foam, 0, 1)[..., None]

    image = Image.fromarray(np.clip(picture, 0, 255).astype(np.uint8))
    shade = Image.new("L", (W, H))
    for cx, cy, w in ((420, 905, 420), (1610, 800, 330)):
        ImageDraw.Draw(shade).ellipse((cx - w, cy - w * 0.13, cx + w, cy + w * 0.13), fill=92)
    image.paste((120, 104, 92), mask=shade.filter(ImageFilter.GaussianBlur(16)))
    draw = ImageDraw.Draw(image)
    palm(draw, 250, 905, 760, 190, (62, 78, 52))
    palm(draw, 1690, 800, 560, -150, (76, 94, 66))
    return image.filter(ImageFilter.GaussianBlur(0.8))


def studio() -> Image.Image:
    y, x = np.mgrid[0:H, 0:W].astype(float)
    light = np.exp(-(((x - W * 0.5) / 900) ** 2 + ((y - H * 0.36) / 560) ** 2))
    wall = 92 + 84 * light
    floor = 104 + 66 * np.exp(-(((x - W * 0.5) / 980) ** 2 + ((y - H * 0.9) / 260) ** 2))
    bend = 1 / (1 + np.exp(-(y - H * 0.74) / 34))  # a paper roll: wall and floor without a corner
    grey = wall * (1 - bend) + floor * bend + (RNG.random((H, W)) - 0.5) * 2.4
    return Image.fromarray(np.clip(np.stack([grey, grey * 1.004, grey * 1.016], 2), 0, 255).astype(np.uint8))


if __name__ == "__main__":
    for draw in (beach, studio):
        file = UI / f"{draw.__name__}.webp"
        draw().save(file, quality=80, method=6)
        print(file.name, file.stat().st_size // 1024, "KB")
