"""Frame renderer.

Draws one frame of a sorting race with Pillow.  Mark geometry follows the
reference spec: bars are anchored to the baseline, carry 4px rounded data-ends
and a 2px surface gap between neighbours, and the grid/axis furniture stays
recessive.  Each panel is directly labelled, so a viewer never has to decode a
colour to know which algorithm they are watching.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Sequence, Tuple

from PIL import Image, ImageDraw

from . import theme
from .algorithms import Trace

BAR_GAP = 2
BAR_RADIUS = 4


def fit(d: "ImageDraw.ImageDraw", text: str, max_w: int, factory, size: int,
        floor: int = 10):
    """Largest font from `factory` at which `text` still fits `max_w`."""
    while size > floor:
        f = factory(size)
        if d.textlength(text, font=f) <= max_w:
            return f
        size -= 2
    return factory(floor)


# --------------------------------------------------------------------------
# per-algorithm playback state
# --------------------------------------------------------------------------


@dataclass
class Runner:
    trace: Trace
    array: List[int] = field(default_factory=list)
    cursor: int = 0
    ops: int = 0
    rank: int = 0
    rounds: int = 0
    carry: float = 0.0
    #: 1.0 the instant a round completes, then decays -- marks the moment in
    #: rounds mode, where a panel resets instead of staying green
    flash: float = 0.0
    done_frame: int = -1
    #: index -> highlight intensity, decays every frame
    heat: dict = field(default_factory=dict)
    #: index -> 1.0 when the last event wrote there
    writes: dict = field(default_factory=dict)

    def __post_init__(self):
        self.array = list(self.trace.initial)

    def load(self, trace: Trace) -> None:
        """Swap in a fresh array, keeping the cumulative ops and round counts."""
        self.trace = trace
        self.array = list(trace.initial)
        self.cursor = 0
        self.heat.clear()
        self.writes.clear()

    def take(self, per_frame: float) -> int:
        """Fractional pacing: return how many events to run this frame."""
        self.carry += per_frame
        # the epsilon matters: without it float residue leaves the slowest
        # algorithm one event short of finishing on the final work frame
        count = int(self.carry + 1e-9)
        self.carry -= count
        return count

    @property
    def finished(self) -> bool:
        return self.cursor >= len(self.trace.frames)

    def step(self, count: int) -> List[Tuple]:
        """Advance `count` events, returning the ones consumed."""
        consumed = []
        for _ in range(count):
            if self.finished:
                break
            ev, touched = self.trace.frames[self.cursor]
            self.cursor += 1
            self.ops += 1
            kind = ev[0]
            if kind == "swap":
                i, j = ev[1], ev[2]
                self.array[i], self.array[j] = self.array[j], self.array[i]
                self.writes[i] = 1.0
                self.writes[j] = 1.0
            elif kind == "set":
                self.array[ev[1]] = ev[2]
                self.writes[ev[1]] = 1.0
            for idx in touched:
                self.heat[idx] = 1.0
            consumed.append(ev)
        return consumed

    def cool(self, decay: float = 0.68) -> None:
        self.heat = {k: v * decay for k, v in self.heat.items() if v * decay > 0.05}
        self.writes = {k: v * decay for k, v in self.writes.items() if v * decay > 0.05}
        self.flash = self.flash * 0.90 if self.flash > 0.02 else 0.0


# --------------------------------------------------------------------------
# layout
# --------------------------------------------------------------------------


@dataclass
class Box:
    x: int
    y: int
    w: int
    h: int

    @property
    def right(self) -> int:
        return self.x + self.w

    @property
    def bottom(self) -> int:
        return self.y + self.h


@dataclass
class Layout:
    size: Tuple[int, int]
    title: Box
    panels: List[Box]
    footer: Box
    scale: float          # 1.0 at 1080px wide, used to size type


def stack_layout(width: int, height: int, count: int) -> Layout:
    s = width / 1080
    margin = round(48 * s)
    title_h = round(300 * s)
    footer_h = round(110 * s)
    gap = round(24 * s)
    area_y = title_h
    area_h = height - title_h - footer_h
    panel_h = (area_h - gap * (count - 1)) // count
    panels = [
        Box(margin, area_y + i * (panel_h + gap), width - margin * 2, panel_h)
        for i in range(count)
    ]
    return Layout(
        (width, height),
        Box(margin, round(56 * s), width - margin * 2, title_h - round(56 * s)),
        panels,
        Box(margin, height - footer_h, width - margin * 2, footer_h),
        s,
    )


def grid_layout(width: int, height: int, count: int, cols: int) -> Layout:
    s = width / 1920
    margin = round(56 * s)
    title_h = round(210 * s)
    footer_h = round(86 * s)
    gap = round(20 * s)
    rows = (count + cols - 1) // cols
    area_h = height - title_h - footer_h
    cell_w = (width - margin * 2 - gap * (cols - 1)) // cols
    cell_h = (area_h - gap * (rows - 1)) // rows
    panels = []
    for i in range(count):
        r, c = divmod(i, cols)
        panels.append(
            Box(margin + c * (cell_w + gap), title_h + r * (cell_h + gap), cell_w, cell_h)
        )
    return Layout(
        (width, height),
        Box(margin, round(40 * s), width - margin * 2, title_h - round(40 * s)),
        panels,
        Box(margin, height - footer_h, width - margin * 2, footer_h),
        s,
    )


# --------------------------------------------------------------------------
# drawing
# --------------------------------------------------------------------------


def _bar(d: ImageDraw.ImageDraw, x: float, w: float, baseline: int, h: float, color) -> None:
    if h < 1 or w < 1:
        return
    x0, x1 = round(x), round(x + w)
    y0, y1 = round(baseline - h), baseline
    if x1 <= x0:
        x1 = x0 + 1
    r = min(BAR_RADIUS, (x1 - x0) // 2, max(0, (y1 - y0) // 2))
    if r >= 1:
        d.rounded_rectangle([x0, y0, x1, y1], radius=r,
                            corners=(True, True, False, False), fill=color)
    else:
        d.rectangle([x0, y0, x1, y1], fill=color)


def draw_panel(d: ImageDraw.ImageDraw, box: Box, runner: Runner, layout: Layout,
               n_max: int, total_panels: int, mode: str = "race",
               display_label: str | None = None, show_complexity: bool = True) -> None:
    s = layout.scale
    done = runner.finished and mode == "race"
    radius = round(18 * s)
    bg = theme.PANEL_DONE if done else theme.mix(theme.PANEL, theme.PANEL_DONE,
                                                 runner.flash)
    d.rounded_rectangle([box.x, box.y, box.right, box.bottom], radius=radius,
                        fill=bg)

    pad = round(26 * s)
    header_h = round(66 * s)
    label_f = theme.semibold(round(40 * s))
    meta_f = theme.mono_regular(round(27 * s))
    ops_f = theme.mono(round(31 * s))

    # ---- header: direct label (identity is never colour-alone) ----------
    d.text((box.x + pad, box.y + round(16 * s)),
           display_label if display_label is not None else runner.trace.label,
           font=label_f, fill=theme.TEXT_PRIMARY)
    if show_complexity:
        comp = runner.trace.complexity
        cw = d.textlength(comp, font=meta_f)
        d.text((box.right - pad - cw, box.y + round(26 * s)), comp,
               font=meta_f, fill=theme.TEXT_FAINT)

    # ---- bars -----------------------------------------------------------
    chart = Box(box.x + pad, box.y + header_h,
                box.w - pad * 2, box.h - header_h - round(44 * s))
    n = len(runner.array)
    slot = chart.w / n
    bar_w = max(1.0, slot - BAR_GAP)
    baseline = chart.bottom
    for i, v in enumerate(runner.array):
        frac = (v - 1) / max(1, n_max - 1)
        h = chart.h * (0.06 + 0.94 * frac)
        if done:
            color = theme.FINISHED
        else:
            color = theme.ramp(frac)
            if runner.flash > 0.02:
                color = theme.mix(color, theme.FINISHED, runner.flash)
            heat = runner.heat.get(i, 0.0)
            wr = runner.writes.get(i, 0.0)
            if wr > 0.05:
                color = theme.mix(color, theme.WRITING, wr ** 0.45)
            elif heat > 0.05:
                color = theme.mix(color, theme.COMPARING, heat ** 0.45)
        _bar(d, chart.x + i * slot, bar_w, baseline, h, color)

    # ---- footer row: ops counter + rank badge ---------------------------
    fy = chart.bottom + round(10 * s)
    d.text((box.x + pad, fy), f"{runner.ops:,} ops", font=ops_f,
           fill=theme.FINISHED if done else theme.TEXT_SECONDARY)
    if mode == "rounds":
        label = f"{runner.rounds} sorted"
        bw = d.textlength(label, font=ops_f)
        d.text((box.right - pad - bw, fy), label, font=ops_f,
               fill=theme.FINISHED if runner.rounds else theme.TEXT_FAINT)
    elif done and runner.rank:
        badge = f"#{runner.rank}"
        bw = d.textlength(badge, font=ops_f)
        d.text((box.right - pad - bw, fy), badge, font=ops_f, fill=theme.FINISHED)
    elif not done:
        pct = runner.cursor / max(1, len(runner.trace.frames))
        label = f"{pct * 100:4.0f}%"
        bw = d.textlength(label, font=ops_f)
        d.text((box.right - pad - bw, fy), label, font=ops_f, fill=theme.TEXT_FAINT)


def draw_frame(layout: Layout, runners: Sequence[Runner], title: str, subtitle: str,
               footnote: str, n_max: int, progress: float,
               mode: str = "race", blind: bool = False) -> Image.Image:
    im = Image.new("RGB", layout.size, theme.SURFACE)
    d = ImageDraw.Draw(im)
    s = layout.scale

    # ---- title ----------------------------------------------------------
    tf = fit(d, title, layout.title.w, theme.display, round(76 * s), floor=34)
    sf = fit(d, subtitle, layout.title.w, theme.regular, round(38 * s), floor=20)
    d.text((layout.title.x, layout.title.y), title, font=tf, fill=theme.TEXT_PRIMARY)
    # seat the subtitle under the title's real ink, not a fixed offset -- the
    # grid layout has a shorter title block and a fixed offset collided with
    # the first row of panels
    t_bottom = d.textbbox((layout.title.x, layout.title.y), title, font=tf)[3]
    sub_y = t_bottom + round(16 * s)
    d.text((layout.title.x, sub_y), subtitle, font=sf, fill=theme.TEXT_SECONDARY)

    for i, (box, runner) in enumerate(zip(layout.panels, runners)):
        # blind mode withholds the identity until the closing card, so the
        # viewer has to judge from the bars and the sound alone
        label = chr(ord("A") + i) if blind else None
        draw_panel(d, box, runner, layout, n_max, len(runners), mode,
                   display_label=label, show_complexity=not blind)

    # ---- footer: recessive progress rail + note -------------------------
    f = layout.footer
    rail_h = round(6 * s)
    rail_y = f.y + round(14 * s)
    d.rounded_rectangle([f.x, rail_y, f.right, rail_y + rail_h],
                        radius=rail_h // 2, fill=(0x2E, 0x2E, 0x2E))
    if progress > 0:
        w = max(rail_h, round(f.w * min(1.0, progress)))
        d.rounded_rectangle([f.x, rail_y, f.x + w, rail_y + rail_h],
                            radius=rail_h // 2, fill=theme.FINISHED)
    ff = fit(d, footnote, f.w, theme.mono_regular, round(26 * s), floor=14)
    d.text((f.x, rail_y + round(22 * s)), footnote, font=ff, fill=theme.TEXT_FAINT)
    return im
