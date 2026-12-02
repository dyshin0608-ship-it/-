"""Thumbnail generator.

A narration-free video has to sell itself twice: once in the thumbnail and once
in the first second. This draws the thumbnail from the same theme and the same
algorithm traces as the video, so the bars on the card are a real partially
sorted state of the run it links to -- not a decorative mock-up.

    python3 -m tools.thumbnail --algos bubble,heap,quick --headline "THE SLOW THREE"
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from visrace import theme  # noqa: E402
from visrace.algorithms import ALGORITHMS, Trace  # noqa: E402
from visrace.build import make_data  # noqa: E402
from visrace.overlays import wrap  # noqa: E402
from visrace.render import Runner  # noqa: E402

W, H = 1280, 720
PAD = 60
LEFT_SHARE = 0.56


def partial_state(key: str, items: int, seed: int, shape: str, fraction: float):
    """The array mid-run, so the card shows real work rather than noise."""
    trace = Trace(key, make_data(items, seed, shape))
    runner = Runner(trace)
    runner.step(int(len(trace) * fraction))
    return runner.array, trace


def _mini_panel(d: ImageDraw.ImageDraw, x: int, y: int, w: int, h: int,
                values, label: str, n_max: int) -> None:
    d.rounded_rectangle([x, y, x + w, y + h], radius=12, fill=theme.PANEL)
    pad = 14
    head = 30
    f = theme.semibold(23)
    d.text((x + pad, y + 9), label, font=f, fill=theme.TEXT_PRIMARY)
    chart_y = y + head + 6
    chart_h = h - head - 14
    n = len(values)
    slot = (w - pad * 2) / n
    bw = max(1.0, slot - 2)
    base = chart_y + chart_h
    for i, v in enumerate(values):
        frac = (v - 1) / max(1, n_max - 1)
        bh = chart_h * (0.08 + 0.92 * frac)
        x0 = round(x + pad + i * slot)
        x1 = max(x0 + 1, round(x + pad + i * slot + bw))
        d.rectangle([x0, round(base - bh), x1, base], fill=theme.ramp(frac))


def build(headline: str, keys, items: int, seed: int, shape: str,
          kicker: str = "") -> Image.Image:
    im = Image.new("RGB", (W, H), theme.SURFACE)
    d = ImageDraw.Draw(im)

    left_w = round(W * LEFT_SHARE) - PAD
    right_x = round(W * LEFT_SHARE) + 10
    right_w = W - right_x - PAD

    # accent rule -- the one spot of colour that is not data
    d.rounded_rectangle([PAD, PAD, PAD + 120, PAD + 9], radius=4,
                        fill=theme.FINISHED)

    # headline, as large as it can be without wrapping past three lines
    size = 116
    while size > 46:
        font = theme.display(size)
        lines = wrap(d, headline, font, left_w)
        if len(lines) <= 3 and all(d.textlength(l, font=font) <= left_w
                                   for l in lines):
            break
        size -= 4
    line_h = round(size * 1.06)
    block_h = len(lines) * line_h
    y = max(PAD + 54, (H - block_h) // 2 - 20)
    for ln in lines:
        d.text((PAD, y), ln, font=font, fill=theme.TEXT_PRIMARY)
        y += line_h

    if kicker:
        kf = theme.mono_regular(26)
        while d.textlength(kicker, font=kf) > left_w and kf.size > 14:
            kf = theme.mono_regular(kf.size - 2)
        d.text((PAD, H - PAD - 30), kicker, font=kf, fill=theme.TEXT_SECONDARY)

    # right column: up to three real mid-run states from this episode
    show = list(keys)[:3]
    gap = 16
    panel_h = (H - PAD * 2 - gap * (len(show) - 1)) // max(1, len(show))
    for i, key in enumerate(show):
        values, trace = partial_state(key, items, seed, shape, 0.42 + i * 0.12)
        _mini_panel(d, right_x, PAD + i * (panel_h + gap), right_w, panel_h,
                    values, trace.label, max(values))
    return im


def main(argv=None):
    p = argparse.ArgumentParser(prog="tools.thumbnail")
    p.add_argument("--algos", default="bubble,heap,quick")
    p.add_argument("--headline", default="WHICH SORT IS FASTEST?")
    p.add_argument("--kicker", default="")
    p.add_argument("--items", type=int, default=48)
    p.add_argument("--seed", type=int, default=20261202)
    p.add_argument("--shape", default="shuffle")
    p.add_argument("--out", default="out/thumbnail.png")
    args = p.parse_args(argv)

    keys = [k.strip() for k in args.algos.split(",") if k.strip()]
    for k in keys:
        if k not in ALGORITHMS:
            raise SystemExit(f"unknown algorithm {k!r}")
    kicker = args.kicker or f"{args.items} items  |  no narration  |  sound = data"
    im = build(args.headline, keys, args.items, args.seed, args.shape, kicker)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    im.save(args.out)
    print(f"wrote {args.out}  ({im.width}x{im.height})")
    return args.out


if __name__ == "__main__":
    main()
