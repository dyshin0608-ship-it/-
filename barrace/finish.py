"""The finishing pass: gradients, shadow, grain, vignette.

Flat fills and a flat background read as a spreadsheet with animation on it.
What separates a chart that looks made from one that looks rendered is almost
all in this layer -- depth under the marks, a light source, and a little
texture over everything so the frame is not mathematically clean.

Everything here is precomputed and cached. A grain field generated per frame
would cost more than the chart does.
"""

from __future__ import annotations

from typing import Dict, Tuple

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

from visrace import theme

_grad_cache: Dict[Tuple, Image.Image] = {}
_grain_cache: Dict[Tuple[int, int], list] = {}
_vignette_cache: Dict[Tuple[int, int], Image.Image] = {}
_shadow_cache: Dict[Tuple[int, int, int], Image.Image] = {}

#: how many grain fields to cycle; one still frame of noise reads as dirt on
#: the lens, a cycling field reads as film
GRAIN_FRAMES = 6


def bar_fill(size: Tuple[int, int], colour, radius: int) -> Image.Image:
    """A rounded bar with a top-lit vertical gradient, as an RGBA sprite."""
    w, h = max(1, size[0]), max(1, size[1])
    key = (w, h, colour, radius)
    if key in _grad_cache:
        return _grad_cache[key]

    top = theme.mix(colour, (255, 255, 255), 0.28)
    bottom = theme.mix(colour, (0, 0, 0), 0.22)
    ramp = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
    rgb = np.empty((h, w, 3), dtype=np.uint8)
    for i in range(3):
        rgb[:, :, i] = (top[i] + (bottom[i] - top[i]) * ramp).astype(np.uint8)

    sprite = Image.fromarray(rgb, "RGB").convert("RGBA")
    mask = Image.new("L", (w, h), 0)
    r = max(0, min(radius, w // 2, h // 2))
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], radius=r,
                                           fill=255)
    sprite.putalpha(mask)
    _grad_cache[key] = sprite
    return sprite


def shadow(size: Tuple[int, int], radius: int, blur: int = 7) -> Image.Image:
    """A soft dark plate to sit under a bar, so it has somewhere to sit."""
    w, h = max(1, size[0]), max(1, size[1])
    key = (w, h, radius)
    if key in _shadow_cache:
        return _shadow_cache[key]
    pad = blur * 3
    plate = Image.new("RGBA", (w + pad * 2, h + pad * 2), (0, 0, 0, 0))
    r = max(0, min(radius, w // 2, h // 2))
    ImageDraw.Draw(plate).rounded_rectangle(
        [pad, pad, pad + w - 1, pad + h - 1], radius=r, fill=(0, 0, 0, 150))
    _shadow_cache[key] = plate.filter(ImageFilter.GaussianBlur(blur))
    return _shadow_cache[key]


def _grain_fields(size: Tuple[int, int]) -> list:
    if size not in _grain_cache:
        w, h = size
        rng = np.random.default_rng(11)
        small = (max(2, w // 3), max(2, h // 3))
        fields = []
        for _ in range(GRAIN_FRAMES):
            noise = rng.normal(0, 7.0, (small[1], small[0])).astype(np.float32)
            img = Image.fromarray(
                np.clip(noise + 128, 0, 255).astype(np.uint8), "L")
            fields.append(img.resize(size, Image.BILINEAR))
        _grain_cache[size] = fields
    return _grain_cache[size]


def _vignette(size: Tuple[int, int]) -> Image.Image:
    if size not in _vignette_cache:
        w, h = size
        small = (max(2, w // 20), max(2, h // 20))
        yy, xx = np.mgrid[0:small[1], 0:small[0]].astype(np.float32)
        cx, cy = (small[0] - 1) / 2, (small[1] - 1) / 2
        dist = np.sqrt(((xx - cx) / cx) ** 2 + ((yy - cy) / cy) ** 2)
        # Starts late and stays shallow on purpose: at 0.62 and 165 it
        # reached the title in the top corner and turned white text grey.
        # A vignette is meant to be felt, not read.
        fall = np.clip((dist - 0.88) / 0.70, 0.0, 1.0) ** 1.7
        plate = Image.fromarray((fall * 80).astype(np.uint8), "L")
        _vignette_cache[size] = plate.resize(size, Image.BICUBIC)
    return _vignette_cache[size]


_vig_rgb_cache: Dict[Tuple[int, int], Image.Image] = {}
_grain_rgb_cache: Dict[Tuple[int, int], list] = {}


def _vignette_rgb(size: Tuple[int, int]) -> Image.Image:
    """The vignette as a multiply layer: white in the centre, dark at the
    edges, so one ImageChops.multiply does the whole thing in C."""
    if size not in _vig_rgb_cache:
        inv = _vignette(size).point(lambda v: 255 - v)
        _vig_rgb_cache[size] = Image.merge("RGB", (inv, inv, inv))
    return _vig_rgb_cache[size]


def _grain_rgb(size: Tuple[int, int]) -> list:
    if size not in _grain_rgb_cache:
        _grain_rgb_cache[size] = [Image.merge("RGB", (f, f, f))
                                  for f in _grain_fields(size)]
    return _grain_rgb_cache[size]


def polish(frame: Image.Image, index: int, grain: float = 1.0,
           vignette: float = 1.0) -> Image.Image:
    """Grain and vignette over a finished frame.

    Both steps run through ImageChops, which is C. A numpy version of the
    same maths was measured at nearly twice the cost, because converting a
    1080x1920 frame to float and back dominates the arithmetic.
    """
    out = frame
    if vignette > 0.01:
        out = ImageChops.multiply(out, _vignette_rgb(frame.size))
    if grain > 0.01:
        out = Image.blend(out, _grain_rgb(frame.size)[index % GRAIN_FRAMES],
                          0.035 * grain)
    return out
