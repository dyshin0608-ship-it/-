"""A slowly drifting field, cheap enough to render for hours.

The chart renderer costs about 45ms a frame, which is four hours of work for
a three hour video. Nothing here touches a full-resolution float array: the
colour field is computed small, handed to Pillow to enlarge, and only the
sharp elements (motes, text) are drawn at output size.

The field never loops. Phases advance on irrational-ish ratios so the
pattern does not return, for the same policy reason the audio does not.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

#: the field is computed at this size and enlarged; smooth gradients survive
FIELD = (480, 270)

FONT_DIRS = (
    "/usr/share/fonts/truetype/dejavu",
    "/usr/share/fonts/truetype/liberation",
)


def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    names = (["DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"] if bold
             else ["DejaVuSans.ttf", "LiberationSans-Regular.ttf"])
    for d in FONT_DIRS:
        for n in names:
            p = Path(d) / n
            if p.exists():
                return ImageFont.truetype(str(p), size)
    return ImageFont.load_default()


#: Each palette is a handful of stops walked through to build a 256-entry LUT.
#: Stops run dark to light, and most of the field lands in the first half:
#: a sleep or focus screen that glows is a screen people turn off. The
#: brightest stop is reached only at the crest of a band.
PALETTES: dict[str, Sequence[tuple[int, int, int]]] = {
    "midnight": ((3, 4, 9), (6, 10, 24), (12, 22, 48), (24, 44, 86),
                 (48, 84, 140), (104, 152, 206)),
    "ember":    ((6, 3, 4), (16, 7, 9), (40, 14, 16), (82, 30, 26),
                 (140, 60, 36), (206, 118, 66)),
    "moss":     ((3, 6, 6), (7, 16, 15), (14, 32, 29), (26, 60, 50),
                 (52, 100, 80), (108, 162, 126)),
    "violet":   ((5, 3, 10), (12, 8, 24), (26, 16, 46), (48, 30, 82),
                 (84, 54, 130), (142, 104, 190)),
    "ash":      ((4, 4, 5), (10, 11, 13), (22, 24, 28), (42, 45, 52),
                 (74, 80, 90), (130, 138, 152)),
}


def lut(name: str) -> np.ndarray:
    stops = PALETTES[name]
    xs = np.linspace(0.0, 255.0, len(stops))
    out = np.zeros((256, 3), dtype=np.uint8)
    grid = np.arange(256, dtype=np.float32)
    for c in range(3):
        out[:, c] = np.interp(grid, xs, [s[c] for s in stops]).astype(np.uint8)
    return out


@dataclass
class Mote:
    x: float
    y: float
    vx: float
    vy: float
    size: int
    alpha: int


class Field:
    """The drifting colour field plus its motes."""

    def __init__(self, size: tuple[int, int] = (1920, 1080),
                 palette: str = "midnight", seed: int = 20261207,
                 motes: int = 34, drift: float = 1.0):
        self.size = size
        self.lut = lut(palette)
        self.rng = np.random.default_rng(seed)
        self.drift = drift
        fw, fh = FIELD
        ys, xs = np.mgrid[0:fh, 0:fw]
        self.gx = (xs / fw).astype(np.float32)
        self.gy = (ys / fh).astype(np.float32)
        # a soft vignette, baked into the small field so the enlarge is free
        cx, cy = self.gx - 0.5, (self.gy - 0.5) * (fh / fw)
        r = np.sqrt(cx * cx + cy * cy) / 0.56
        self.vignette = np.clip(1.0 - 0.60 * r ** 1.8, 0.0, 1.0).astype(np.float32)
        self._sprites = {s: self._sprite(s) for s in (3, 5, 8, 13)}
        w, h = size
        self.last_t: float | None = None
        self.motes = [
            Mote(float(self.rng.uniform(0, w)), float(self.rng.uniform(0, h)),
                 float(self.rng.uniform(-4.5, 4.5)),
                 float(self.rng.uniform(-7.0, -1.2)),
                 int(self.rng.choice([3, 3, 5, 5, 8, 13])),
                 int(self.rng.integers(14, 52)))
            for _ in range(motes)
        ]

    @staticmethod
    def _sprite(size: int) -> Image.Image:
        pad = size * 3
        img = Image.new("L", (pad, pad), 0)
        d = ImageDraw.Draw(img)
        d.ellipse((size, size, pad - size, pad - size), fill=255)
        return img.filter(ImageFilter.GaussianBlur(size * 0.7))

    def _raw(self, t: float) -> np.ndarray:
        """The field in 0..1, computed at FIELD resolution."""
        d = self.drift
        x, y = self.gx, self.gy
        # domain warp: two slow fields displace the ones that get drawn
        u = np.sin(2.1 * x + 0.0130 * d * t) + np.cos(1.7 * y - 0.0091 * d * t)
        v = np.sin(1.3 * y + 0.0107 * d * t) + np.cos(2.6 * x + 0.0071 * d * t)
        # ridged terms: abs() folds the wave so crests read as bands of light
        # against a dark field, rather than one soft blob across the frame.
        b1 = 1.0 - np.abs(np.sin(4.3 * y + 1.05 * u + 0.0061 * d * t))
        b2 = 1.0 - np.abs(np.sin(3.1 * (x * 0.6 + y) + 0.9 * v - 0.0047 * d * t))
        wash = 0.5 + 0.5 * np.sin(1.4 * (x + 0.7 * y) + 0.0033 * d * t)
        f = 0.54 * b1 ** 1.8 + 0.36 * b2 ** 2.2 + 0.26 * wash
        f = np.clip(f, 0.0, 1.0) ** 1.15          # hold the shadows down
        return np.clip(f * self.vignette, 0.0, 1.0)

    def frame(self, t: float) -> Image.Image:
        idx = (self._raw(t) * 255.0).astype(np.uint8)
        small = Image.fromarray(self.lut[idx], "RGB")
        img = small.resize(self.size, Image.BILINEAR)
        dt = 0.1 if self.last_t is None else max(0.0, min(1.0, t - self.last_t))
        self.last_t = t
        self._paint_motes(img, dt)
        return img

    def _paint_motes(self, img: Image.Image, dt: float = 0.1) -> None:
        w, h = self.size
        glow = Image.new("L", self.size, 0)
        for m in self.motes:
            m.x += m.vx * dt
            m.y += m.vy * dt
            if m.y < -40:
                m.y = h + 20
                m.x = float(self.rng.uniform(0, w))
            if m.x < -40:
                m.x = w + 20
            elif m.x > w + 40:
                m.x = -20.0
            sp = self._sprites[m.size]
            px = int(m.x) - sp.width // 2
            py = int(m.y) - sp.height // 2
            if -sp.width < px < w and -sp.height < py < h:
                region = glow.crop((px, py, px + sp.width, py + sp.height))
                glow.paste(Image.blend(region, sp, m.alpha / 255.0), (px, py))
        img.paste(Image.new("RGB", self.size, (182, 204, 238)), (0, 0), glow)


def draw_text(img: Image.Image, title: str, subtitle: str = "",
              alpha: float = 1.0, anchor: str = "centre") -> None:
    """Burn a title onto a frame. Only called on frames that need it."""
    if alpha <= 0.004:
        return
    w, h = img.size
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    big = _font(max(28, w // 22), bold=True)
    small = _font(max(18, w // 46))
    a = int(round(255 * min(1.0, max(0.0, alpha))))
    if anchor == "centre":
        cy = h // 2
        d.text((w // 2, cy), title, font=big, fill=(242, 246, 253, a),
               anchor="mm")
        if subtitle:
            d.text((w // 2, cy + big.size), subtitle, font=small,
                   fill=(198, 208, 224, int(a * 0.82)), anchor="mm")
    else:
        pad = w // 24
        d.text((pad, h - pad - small.size * 2), title, font=small,
               fill=(226, 234, 246, a))
        if subtitle:
            d.text((pad, h - pad), subtitle, font=small,
                   fill=(176, 188, 208, int(a * 0.8)), anchor="ls")
    img.paste(Image.alpha_composite(img.convert("RGBA"), layer).convert("RGB"),
              (0, 0))
