"""Visual tokens.

Colors come from the validated reference palette for the dark surface.  The
three functional states (resting / comparing / finished) use categorical slots
1, 2 and 3 -- the only trio that passes the all-pairs CVD gate on this surface
(worst pair dE 12.8 deutan).  Green was rejected: against the comparing-orange
it scores dE 3.2 and is invisible to deuteranopes.

Bar height encodes magnitude, so the resting bars are a single-hue sequential
ramp (blue, light = large).  Identity of each panel is carried by its direct
text label and its position, never by color alone.
"""

from __future__ import annotations

from PIL import ImageFont

# ---------------------------------------------------------------- surfaces
SURFACE = (0x19, 0x19, 0x19)
PANEL = (0x21, 0x21, 0x21)
PANEL_DONE = (0x1C, 0x26, 0x25)

TEXT_PRIMARY = (0xEF, 0xEF, 0xEF)
TEXT_SECONDARY = (0x9C, 0x9C, 0x9C)
TEXT_FAINT = (0x6A, 0x6A, 0x6A)

# ---------------------------------------------------------------- states
COMPARING = (0xE7, 0x66, 0x24)      # categorical slot 2, orange
FINISHED = (0x00, 0xA8, 0x88)       # categorical slot 3, aqua
WRITING = (0xEF, 0xEF, 0xEF)        # a write flashes to the text ink

# ------------------------------------------------- sequential blue ramp
# dark-mode ordinal floor: never darker than step 600 (#1757ac, 2.51:1)
BLUE_RAMP = [
    (0x17, 0x57, 0xAC),  # 600  (smallest value)
    (0x1B, 0x64, 0xBE),  # 550
    (0x23, 0x70, 0xCD),  # 500
    (0x25, 0x7D, 0xE0),  # 450
    (0x33, 0x8C, 0xED),  # 400
    (0x51, 0x9C, 0xED),  # 350
    (0x6A, 0xAB, 0xF1),  # 300
    (0x84, 0xB9, 0xF3),  # 250
    (0x9D, 0xC8, 0xF7),  # 200
    (0xB6, 0xD5, 0xF8),  # 150
    (0xCC, 0xE3, 0xFD),  # 100  (largest value)
]


def ramp(fraction: float) -> tuple[int, int, int]:
    """Sample the sequential ramp. fraction 0 = smallest, 1 = largest."""
    if fraction <= 0:
        return BLUE_RAMP[0]
    if fraction >= 1:
        return BLUE_RAMP[-1]
    pos = fraction * (len(BLUE_RAMP) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(BLUE_RAMP) - 1)
    t = pos - lo
    a, b = BLUE_RAMP[lo], BLUE_RAMP[hi]
    return (
        round(a[0] + (b[0] - a[0]) * t),
        round(a[1] + (b[1] - a[1]) * t),
        round(a[2] + (b[2] - a[2]) * t),
    )


def mix(a, b, t: float):
    """Linear blend, t=0 -> a, t=1 -> b."""
    t = max(0.0, min(1.0, t))
    return (
        round(a[0] + (b[0] - a[0]) * t),
        round(a[1] + (b[1] - a[1]) * t),
        round(a[2] + (b[2] - a[2]) * t),
    )


# ---------------------------------------------------------------- type
_INTER = "/usr/share/fonts/opentype/inter/Inter{}.otf"
_MONO = "/usr/share/fonts/truetype/jetbrains-mono/JetBrainsMono-{}.ttf"
#: Inter and JetBrains Mono have no Hangul; this is the only installed face
#: that does, so every weight of the Korean build comes from it.
HANGUL = "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"

_LANG = "en"


def use_language(lang: str) -> None:
    """Switch the typeface set. Korean text renders as empty boxes in Inter."""
    global _LANG
    if lang not in ("en", "ko"):
        raise ValueError(f"unknown language {lang!r}")
    _LANG = lang


def language() -> str:
    return _LANG


def display(size: int):
    if _LANG == "ko":
        return ImageFont.truetype(HANGUL, size)
    return ImageFont.truetype(_INTER.format("Display-ExtraBold"), size)


def semibold(size: int):
    if _LANG == "ko":
        return ImageFont.truetype(HANGUL, size)
    return ImageFont.truetype(_INTER.format("-SemiBold"), size)


def regular(size: int):
    if _LANG == "ko":
        return ImageFont.truetype(HANGUL, size)
    return ImageFont.truetype(_INTER.format("-Regular"), size)


def mono(size: int):
    if _LANG == "ko":
        return ImageFont.truetype(HANGUL, size)
    return ImageFont.truetype(_MONO.format("Bold"), size)


def mono_regular(size: int):
    if _LANG == "ko":
        return ImageFont.truetype(HANGUL, size)
    return ImageFont.truetype(_MONO.format("Regular"), size)
