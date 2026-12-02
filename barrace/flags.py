"""Country flags, drawn from the installed colour-emoji font.

A flag beside the name is the single biggest legibility win on a ranking
chart: a viewer recognises Brazil or Japan before they finish reading the
word, and it works for someone who does not read the alphabet the names are
written in.

The flags come from NotoColorEmoji, already on the system, so nothing is
downloaded and no image is licensed from anyone -- the same constraint the
rest of the pipeline works under. The font only renders at its fixed bitmap
size, so each flag is drawn once at that size, cropped and scaled down, then
cached: a race redraws twelve of them sixty-five hundred times.
"""

from __future__ import annotations

from typing import Dict, Optional, Tuple

from PIL import Image, ImageDraw, ImageFont

EMOJI_FONT = "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf"
#: the only size the bitmap font loads at
NATIVE = 109

#: regional codes the emoji font renders as the white "unknown region" flag
#: rather than a real one. Drawing that question mark beside a country name
#: is worse than drawing nothing.
NO_FLAG = {"JG"}            # Channel Islands

_font: Optional[ImageFont.FreeTypeFont] = None
_cache: Dict[Tuple[str, int], Optional[Image.Image]] = {}


def _load() -> Optional[ImageFont.FreeTypeFont]:
    global _font
    if _font is None:
        try:
            _font = ImageFont.truetype(EMOJI_FONT, NATIVE)
        except OSError:
            _font = False          # sentinel: never retry a missing font
    return _font or None


def to_emoji(iso2: str) -> str:
    """'KR' -> the regional-indicator pair that renders as the flag."""
    iso2 = (iso2 or "").strip().upper()
    if len(iso2) != 2 or not iso2.isalpha() or iso2 in NO_FLAG:
        return ""
    return "".join(chr(0x1F1E6 + ord(c) - ord("A")) for c in iso2)


def flag(iso2: str, height: int) -> Optional[Image.Image]:
    """An RGBA flag scaled to `height`, or None when there is no glyph."""
    key = ((iso2 or "").upper(), height)
    if key in _cache:
        return _cache[key]

    font = _load()
    emoji = to_emoji(iso2)
    if font is None or not emoji or height < 4:
        _cache[key] = None
        return None

    canvas = Image.new("RGBA", (NATIVE * 2, NATIVE * 2), (0, 0, 0, 0))
    ImageDraw.Draw(canvas).text((8, 8), emoji, font=font, embedded_color=True)
    box = canvas.getbbox()
    if box is None:
        _cache[key] = None
        return None
    glyph = canvas.crop(box)
    # a missing flag falls back to a single-colour box; treat that as absent
    if len({px[:3] for px in glyph.getdata() if px[3] > 10}) < 3:
        _cache[key] = None
        return None

    width = max(1, round(glyph.width * height / glyph.height))
    _cache[key] = glyph.resize((width, height), Image.LANCZOS)
    return _cache[key]


def paste(canvas: Image.Image, iso2: str, x: int, y: int, height: int,
          opacity: float = 1.0) -> int:
    """Draw the flag with its left edge at x, vertically centred on y.

    Returns the width drawn, or 0 when there is no flag, so callers can lay
    the name out either way.
    """
    img = flag(iso2, height)
    if img is None:
        return 0
    if opacity < 0.99:
        img = img.copy()
        alpha = img.getchannel("A").point(lambda a: int(a * max(0.0, opacity)))
        img.putalpha(alpha)
    canvas.paste(img, (round(x), round(y - img.height / 2)), img)
    return img.width
