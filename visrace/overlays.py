"""Full-frame overlays: the opening hook and the closing standings.

A Short lives or dies on its first second and its last three.  The bars alone
do not say what the viewer is about to watch, and when the run ends the result
is spread across three small counters.  These two overlays state the question
at the start and the answer at the end, both as plain on-screen text so the
video still works with the sound off.
"""

from __future__ import annotations

from typing import List, Sequence

from PIL import Image, ImageDraw

from . import theme

SCRIM = (0x12, 0x12, 0x12)


def wrap(d: ImageDraw.ImageDraw, text: str, font, max_w: int) -> List[str]:
    """Greedy word wrap against a measured font."""
    words, lines, cur = text.split(), [], ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if cur and d.textlength(trial, font=font) > max_w:
            lines.append(cur)
            cur = w
        else:
            cur = trial
    if cur:
        lines.append(cur)
    return lines


def _fit_block(d: ImageDraw.ImageDraw, text: str, factory, size: int,
               max_w: int, max_h: int, floor: int = 28):
    """Largest font at which the wrapped text fits both the width and height."""
    while size > floor:
        font = factory(size)
        lines = wrap(d, text, font, max_w)
        line_h = round(size * 1.18)
        if len(lines) * line_h <= max_h and all(
                d.textlength(ln, font=font) <= max_w for ln in lines):
            return font, lines, line_h
        size -= 3
    font = factory(floor)
    return font, wrap(d, text, font, max_w), round(floor * 1.18)


def _composite(im: Image.Image, layer: Image.Image) -> Image.Image:
    return Image.alpha_composite(im.convert("RGBA"), layer).convert("RGB")


def hook(im: Image.Image, text: str, alpha: float, scale: float,
         primer: Sequence[str] = ()) -> Image.Image:
    """The opening card: states the rule, then asks the question.

    The question alone only works for someone who already knows what a sorting
    visualisation is. Everyone else sees bars twitching and scrolls past, which
    is most of the audience. The primer lines above the question say what a bar
    is and what "done" looks like, so the race means something from the first
    second. The scrim is left slightly transparent so the bars the primer is
    describing are visible behind it.
    """
    if alpha <= 0.01 or not (text or primer):
        return im
    alpha = max(0.0, min(1.0, alpha))
    w, h = im.size
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.rectangle([0, 0, w, h], fill=SCRIM + (int(222 * alpha),))

    pad = round(72 * scale)
    ink = int(255 * alpha)
    avail = w - pad * 2

    primer = [p for p in primer if p]
    primer_h = 0
    if primer:
        p_font, p_lines, p_line_h = _fit_block(
            d, "\n".join(primer), theme.semibold, round(46 * scale),
            avail, h * 0.22, floor=24)
        p_lines = []
        for raw in primer:
            p_lines.extend(wrap(d, raw, p_font, avail))
        primer_h = len(p_lines) * p_line_h + round(46 * scale)

    font, lines, line_h = _fit_block(d, text, theme.display, round(96 * scale),
                                     avail, h * 0.5 - primer_h, floor=40)
    total = len(lines) * line_h + primer_h
    y = (h - total) // 2

    if primer:
        for ln in p_lines:
            lw = d.textlength(ln, font=p_font)
            d.text(((w - lw) / 2, y), ln, font=p_font,
                   fill=theme.FINISHED + (ink,))
            y += p_line_h
        rule_w = round(90 * scale)
        rule_y = y + round(20 * scale)
        d.rounded_rectangle([(w - rule_w) // 2, rule_y,
                             (w + rule_w) // 2, rule_y + round(5 * scale)],
                            radius=3, fill=theme.TEXT_FAINT + (ink,))
        y = rule_y + round(46 * scale)

    for ln in lines:
        lw = d.textlength(ln, font=font)
        d.text(((w - lw) / 2, y), ln, font=font,
               fill=theme.TEXT_PRIMARY + (ink,))
        y += line_h
    return _composite(im, layer)


def standings(im: Image.Image, rows: Sequence[tuple], alpha: float, scale: float,
              heading: str = "RESULT") -> Image.Image:
    """Closing card. `rows` is a sequence of (place, label, metric)."""
    if alpha <= 0.01 or not rows:
        return im
    alpha = max(0.0, min(1.0, alpha))
    w, h = im.size
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.rectangle([0, 0, w, h], fill=SCRIM + (int(232 * alpha),))

    ink = int(255 * alpha)
    head_f = theme.semibold(round(40 * scale))
    place_f = theme.mono(round(52 * scale))
    label_f = theme.semibold(round(58 * scale))
    metric_f = theme.mono(round(44 * scale))

    row_h = round(104 * scale)
    pad = round(72 * scale)
    card_w = w - pad * 2
    total_h = round(90 * scale) + len(rows) * row_h
    top = (h - total_h) // 2

    hw = d.textlength(heading, font=head_f)
    d.text(((w - hw) / 2, top), heading, font=head_f,
           fill=theme.TEXT_SECONDARY + (ink,))

    # measure the widest place marker rather than assuming one: "10th" is
    # half again as wide as "1st" and a fixed offset collides with the label
    gutter = max(d.textlength(str(r[0]), font=place_f) for r in rows)
    label_x = pad + gutter + round(28 * scale)
    metric_w = max(d.textlength(str(r[2]), font=metric_f) for r in rows)
    label_w = card_w - (label_x - pad) - metric_w - round(28 * scale)

    y = top + round(90 * scale)
    for i, (place, label, metric) in enumerate(rows):
        lead = theme.FINISHED if i == 0 else theme.TEXT_PRIMARY
        lf = label_f
        while d.textlength(label, font=lf) > label_w and lf.size > 24:
            lf = theme.semibold(lf.size - 2)
        d.text((pad, y), str(place), font=place_f, fill=lead + (ink,))
        d.text((label_x, y - round(4 * scale)), label, font=lf,
               fill=theme.TEXT_PRIMARY + (ink,))
        mw = d.textlength(metric, font=metric_f)
        d.text((pad + card_w - mw, y), metric, font=metric_f,
               fill=lead + (ink,))
        y += row_h
    return _composite(im, layer)
