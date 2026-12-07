"""Thumbnails for the ambient uploads.

The video itself is deliberately calm, so the thumbnail is where the work
of earning a click happens. It is built from the same field as the video so
the two read as one piece, then carries one very large figure, because a
number a viewer cannot place is the cheapest honest hook there is.

Nothing here invents a figure: `stat` and `line` come from the caller, and
the caller gets them from `ambient.facts`, which checks them against the
data every time it runs.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from .visual import Field, _font

SIZE = (1280, 720)
ACCENT = (255, 206, 84)


@dataclass
class Thumb:
    stat: str
    line: str
    tag: str = ""
    palette: str = "midnight"
    seed: int = 20261207
    at: float = 640.0


def _fit(draw: ImageDraw.ImageDraw, text: str, width: int, height: int,
         start: int, bold: bool = True):
    """The largest font at which `text` fits both the width and the height."""
    size = start
    while size > 14:
        font = _font(size, bold=bold)
        box = draw.textbbox((0, 0), text, font=font)
        if box[2] - box[0] <= width and box[3] - box[1] <= height:
            return font
        size -= 4
    return _font(14, bold=bold)


def render(spec: Thumb, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    field = Field(size=SIZE, palette=spec.palette, seed=spec.seed, motes=26)
    img = field.frame(spec.at)
    w, h = SIZE

    # darken behind the text, whatever the field happens to be doing here
    shade = Image.new("L", SIZE, 0)
    ImageDraw.Draw(shade).rectangle((0, int(h * 0.18), w, h), fill=200)
    img.paste(Image.new("RGB", SIZE, (0, 0, 0)), (0, 0),
              shade.filter(ImageFilter.GaussianBlur(80)))

    d = ImageDraw.Draw(img)
    margin = 72
    inner = w - margin * 2

    stat_font = _fit(d, spec.stat, inner, int(h * 0.42), 420)
    line_font = _fit(d, spec.line, inner, int(h * 0.14), 72)
    sb = d.textbbox((0, 0), spec.stat, font=stat_font)
    lb = d.textbbox((0, 0), spec.line, font=line_font)
    gap = 26
    total = (sb[3] - sb[1]) + gap + (lb[3] - lb[1])

    # centre the block, biased a little low so the badge has clear air
    top = int((h - total) / 2 + h * 0.04)
    sx, sy = margin - sb[0], top - sb[1]
    d.text((sx + 4, sy + 7), spec.stat, font=stat_font, fill=(0, 0, 0))
    d.text((sx, sy), spec.stat, font=stat_font, fill=ACCENT)

    ly = top + (sb[3] - sb[1]) + gap - lb[1]
    d.text((margin - lb[0] + 3, ly + 4), spec.line, font=line_font,
           fill=(1, 2, 6))
    d.text((margin - lb[0], ly), spec.line, font=line_font,
           fill=(238, 244, 254))

    if spec.tag:
        tag_font = _font(30, bold=True)
        tw = d.textlength(spec.tag, font=tag_font)
        d.rounded_rectangle((margin - 14, 44, margin + tw + 14, 96),
                            radius=8, fill=(238, 244, 254))
        d.text((margin, 58), spec.tag, font=tag_font, fill=(8, 10, 18))

    img.save(path, quality=92)
    return path
