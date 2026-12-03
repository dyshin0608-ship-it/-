"""Bar chart race frames.

Horizontal bars ranked by value, sliding as the ranking changes. Identity is
carried by a name on every bar, never by colour: the bars are one hue, because
colouring them by value in a list that is *sorted* by value would make colour
encode rank, and a country would change colour the moment it was overtaken.
The one exception follows an entity rather than a position -- a chosen country
keeps the accent colour wherever it sits, which is what lets a viewer track it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from PIL import Image, ImageDraw

from visrace import theme
from visrace.render import fit

from . import flags
from .data import Series, compact, ranking

BAR_HUE = (0x33, 0x8C, 0xED)
GRID = (0x2B, 0x2B, 0x2B)

_bg_cache: Dict[Tuple[int, int], Image.Image] = {}


def _background(size: Tuple[int, int]) -> Image.Image:
    """Flat charcoal read as a spreadsheet. A radial lift behind the bars and
    a vignette give the frame some depth without competing with the data."""
    if size not in _bg_cache:
        w, h = size
        small = Image.new("RGB", (max(2, w // 24), max(2, h // 24)))
        px = small.load()
        cx, cy = small.width * 0.34, small.height * 0.42
        far = (cx ** 2 + cy ** 2) ** 0.5 or 1.0
        for y in range(small.height):
            for x in range(small.width):
                dist = (((x - cx) ** 2 + (y - cy) ** 2) ** 0.5) / far
                lift = max(0.0, 1.0 - dist) ** 1.5
                px[x, y] = (int(0x19 + 18 * lift),
                            int(0x19 + 20 * lift),
                            int(0x19 + 26 * lift))
        _bg_cache[size] = small.resize(size, Image.BICUBIC)
    return _bg_cache[size].copy()


#: decoded event photos, keyed by (path, width): one race shows the same
#: picture for a couple of hundred frames
_photo_cache: Dict[Tuple[str, int], Optional[Image.Image]] = {}


def _event_photo(path: str, width: int) -> Optional[Image.Image]:
    key = (path, width)
    if key not in _photo_cache:
        try:
            img = Image.open(path).convert("RGB")
        except Exception:                      # noqa: BLE001
            _photo_cache[key] = None
            return None
        target_h = round(width * 9 / 16)
        scale = max(width / img.width, target_h / img.height)
        img = img.resize((max(1, round(img.width * scale)),
                          max(1, round(img.height * scale))), Image.LANCZOS)
        left = (img.width - width) // 2
        top = (img.height - target_h) // 2
        _photo_cache[key] = img.crop((left, top, left + width, top + target_h))
    return _photo_cache[key]


@dataclass
class Board:
    """Eased bar positions, so rank changes slide instead of snapping."""

    rows: int
    #: Measured, not guessed. 0.18 let bars lag so far behind a swap that two
    #: sat on the same row for seconds on tightly-clustered indicators. Easing
    #: harder is not better either: at 0.45 and above the bars chase the
    #: flicker in near-identical values and cross each other far more. 0.42 is
    #: the floor of that curve across every shipped dataset.
    smoothing: float = 0.42
    pos: Dict[str, float] = field(default_factory=dict)
    flash: Dict[str, float] = field(default_factory=dict)
    axis_max: float = 0.0
    #: a challenger must beat the incumbent by this share of the visible
    #: range before the two actually swap
    margin: float = 0.05
    last_order: List[str] = field(default_factory=list)

    def stabilise(self, order: Sequence[str], values: Dict[str, float]) -> List[str]:
        """Hold a rank until the gap is decisive.

        On life expectancy the top twelve sit within a couple of years of each
        other, so the raw ranking swapped neighbours every frame and the bars
        never reached a slot -- two of them would sit on top of each other for
        seconds at a time. Faster easing could not fix that, because the
        target itself was flickering.
        """
        order = list(order)
        if not self.last_order:
            self.last_order = order
            return order
        rank_before = {c: i for i, c in enumerate(self.last_order)}
        # Scale the margin to the spread of the bars actually on screen, not
        # to the axis: life expectancy runs to 85 but its top twelve sit
        # inside three years, so an axis-based threshold was far too small to
        # catch anything.
        visible = [values.get(c, 0.0) for c in order[:self.rows]]
        spread = (max(visible) - min(visible)) if visible else 0.0
        threshold = max(spread, 1e-9) * self.margin
        out = order
        for i in range(len(out) - 1):
            a, b = out[i], out[i + 1]
            was_behind = rank_before.get(a, len(out)) > rank_before.get(b, len(out))
            if was_behind and abs(values.get(a, 0.0) - values.get(b, 0.0)) < threshold:
                out[i], out[i + 1] = b, a      # not decisive: keep the old order
        self.last_order = out
        return out

    def update(self, order: Sequence[str], values: Dict[str, float]) -> None:
        targets = {c: i for i, c in enumerate(order)}
        for c, target in targets.items():
            if c not in self.pos:
                # enter from just below the visible board rather than popping in
                self.pos[c] = max(float(target), self.rows + 0.5)
            self.pos[c] += (target - self.pos[c]) * self.smoothing
        for c in list(self.pos):
            if c not in targets:
                self.pos[c] += (self.rows + 1.5 - self.pos[c]) * self.smoothing
                if self.pos[c] > self.rows + 1.2:
                    del self.pos[c]
        self.flash = {c: v * 0.90 for c, v in self.flash.items() if v > 0.03}

        visible = [c for c in order[:self.rows]]
        peak = max((values[c] for c in visible), default=1.0)
        # ease the axis too, or every overtake makes the whole chart twitch
        self.axis_max = peak if not self.axis_max else (
            self.axis_max + (peak - self.axis_max) * 0.12)

    def mark(self, code: str) -> None:
        self.flash[code] = 1.0

    def drawable(self) -> List[str]:
        inside = [c for c, p in self.pos.items() if p < self.rows + 1.0]
        return sorted(inside, key=lambda c: -self.pos[c])


def _axis_ticks(peak: float, count: int = 4) -> List[float]:
    if peak <= 0:
        return []
    step = peak / count
    mag = 10 ** int(f"{step:e}".split("e")[1])
    for mult in (1, 2, 2.5, 5, 10):
        if mag * mult >= step:
            step = mag * mult
            break
    ticks, v = [], step
    while v < peak * 1.02:
        ticks.append(v)
        v += step
    return ticks


def draw_frame(series: Series, board: Board, values: Dict[str, float],
               year: int, size=(1920, 1080), title: str = "",
               highlight: str = "", subtitle: str = "",
               order: Sequence[str] | None = None,
               event: Optional[Tuple[str, str, float]] = None,
               event_countries: Sequence[str] = (),
               photo: Optional[Tuple[str, str]] = None,
               year_pulse: float = 0.0) -> Image.Image:
    w, h = size
    s = w / 1920
    im = _background((w, h))
    d = ImageDraw.Draw(im)

    margin = round(64 * s)
    head_h = round(190 * s)
    # tall enough for the axis labels AND the source line: at 74px they
    # collided on the same row
    foot_h = round(118 * s)
    chart_y = head_h
    chart_h = h - head_h - foot_h
    row_h = chart_h / board.rows
    bar_h = row_h * 0.74

    # Type and flags scale with the ROW, not the frame width. A vertical
    # frame is half as wide but its rows are three times as tall, and sizing
    # off the width alone gave 18px names beside 160px flags.
    rs = row_h / 69.0                       # 69px is the reference row height

    def _sz(base: float, lo: int, hi: int) -> int:
        return int(max(lo, min(hi, round(base * rs))))

    name_f = theme.semibold(_sz(32, 15, 54))
    val_f = theme.mono(_sz(31, 14, 50))
    rank_f = theme.mono_regular(_sz(26, 12, 42))
    flag_h = max(10, min(round(bar_h * 0.74), _sz(38, 12, 64)))

    # Measure the columns instead of guessing: a fixed value column clipped
    # "7.86T" to "7.86" once the vertical layout made the digits bigger.
    widest = max((values.get(c, 0.0) for c in board.pos), default=0.0)
    value_w = round(d.textlength(compact(widest) + "0", font=val_f)
                    + round(26 * s))
    rank_w = round(d.textlength("12", font=rank_f) + round(16 * s))
    flag_slot = flag_h * 1.45 + round(14 * s)
    label_w = min(round(w * 0.40),
                  max(round(230 * s) + flag_slot, flag_slot + round(170 * s)))

    chart_x = round(margin + rank_w + label_w)
    chart_w = w - chart_x - margin - value_w

    # ---- header -----------------------------------------------------
    tf = fit(d, title, w - margin * 2 - round(430 * s), theme.display,
             round(66 * s), floor=30)
    d.text((margin, round(46 * s)), title, font=tf, fill=theme.TEXT_PRIMARY)
    if subtitle:
        sf = fit(d, subtitle, w - margin * 2 - round(430 * s), theme.regular,
                 round(31 * s), floor=16)
        d.text((margin, round(46 * s) + round(78 * s)), subtitle,
               font=sf, fill=theme.TEXT_SECONDARY)

    ysize = round(118 * s * (1.0 + 0.06 * year_pulse))
    yf = theme.mono(ysize)
    ytxt = str(year)
    yw = d.textlength(ytxt, font=yf)
    d.text((w - margin - yw, round(42 * s) - (ysize - round(118 * s)) // 2),
           ytxt, font=yf,
           fill=theme.mix(theme.TEXT_PRIMARY, theme.FINISHED, year_pulse * 0.8))

    # ---- recessive value grid ---------------------------------------
    gf = theme.mono_regular(round(22 * s))
    for tick in _axis_ticks(board.axis_max):
        gx = chart_x + chart_w * (tick / board.axis_max)
        d.line([(gx, chart_y), (gx, chart_y + chart_h)], fill=GRID, width=1)
        lab = compact(tick)
        d.text((gx - d.textlength(lab, font=gf) / 2, chart_y + chart_h + round(8 * s)),
               lab, font=gf, fill=theme.TEXT_FAINT)

    # ---- bars --------------------------------------------------------
    # The place must come from the real ranking, not from the eased position:
    # mid-slide two bars round to the same slot, which printed a duplicate
    # place and left a gap where the other one should have been.
    # Bars shuffle constantly; a marker that does not say who it happened
    # to leaves the viewer scanning twelve moving rows for the connection.
    marked_codes = set(event_countries) if event is not None else set()

    places = ({c: i + 1 for i, c in enumerate(order)} if order
              else {c: i + 1 for i, c in enumerate(
                  sorted(values, key=lambda c: (-values[c], c)))})

    for code in board.drawable():
        p = board.pos[code]
        y = chart_y + p * row_h + (row_h - bar_h) / 2
        if y > chart_y + chart_h:
            continue
        value = values.get(code, 0.0)
        frac = 0.0 if board.axis_max <= 0 else max(0.0, value / board.axis_max)
        bw = max(2.0, chart_w * frac)

        base = theme.region_colour(series.regions.get(code, ""))
        if code == highlight:
            base = theme.FINISHED
        flash = board.flash.get(code, 0.0)
        # Lift towards white, but never past it: at full strength the first
        # version blew the bar out to a flat white block with a grey halo,
        # which read as a rendering fault rather than an overtake.
        colour = theme.mix(base, (0xFF, 0xFF, 0xFF), min(0.55, flash ** 0.7))

        # fade rows that are sliding out of the board
        if p > board.rows - 1:
            k = max(0.0, 1.0 - (p - (board.rows - 1)))
            colour = theme.mix(theme.SURFACE, colour, k)
            ink = theme.mix(theme.SURFACE, theme.TEXT_PRIMARY, k)
            faint = theme.mix(theme.SURFACE, theme.TEXT_SECONDARY, k)
        else:
            ink, faint = theme.TEXT_PRIMARY, theme.TEXT_SECONDARY

        # the bar swells briefly as it passes someone
        pop = 1.0 + 0.11 * flash
        ph = bar_h * pop
        py = y - (ph - bar_h) / 2
        radius = min(round(6 * s), int(ph // 2))
        if code in marked_codes:
            ring = max(2, round(4 * s))
            d.rounded_rectangle([chart_x - ring, py - ring,
                                 chart_x + bw + ring, py + ph + ring],
                                radius=radius + ring, outline=theme.COMPARING,
                                width=max(2, round(4 * s)))
        if places.get(code) == 1 or flash > 0.03:
            halo = max(2, round(5 * s * (1.0 + flash * 2)))
            # the glow takes the country's own colour, not the flashed one,
            # or an overtaking bar gets a grey ring round it
            d.rounded_rectangle([chart_x - halo, py - halo,
                                 chart_x + bw + halo, py + ph + halo],
                                radius=radius + halo,
                                fill=theme.mix(theme.SURFACE, base,
                                               0.22 + 0.35 * flash))
        d.rounded_rectangle([chart_x, py, chart_x + bw, py + ph],
                            radius=radius, fill=colour)

        # flag first: a viewer recognises the flag before they read the word,
        # and it carries for someone who does not read the Latin alphabet
        flag_img = flags.flag(series.iso2.get(code, ""), flag_h)
        flag_w = (flag_img.width + round(14 * s)) if flag_img else 0

        name = series.names.get(code, code)
        room = label_w - round(18 * s) - flag_w
        nf = name_f
        while d.textlength(name, font=nf) > room and nf.size > 15:
            nf = theme.semibold(nf.size - 2)
        nw = d.textlength(name, font=nf)
        ty = y + (bar_h - nf.size) / 2 - round(3 * s)
        name_x = chart_x - round(18 * s) - nw
        d.text((name_x, ty), name, font=nf, fill=ink)
        if flag_img is not None:
            opacity = 1.0 if p <= board.rows - 1 else max(
                0.0, 1.0 - (p - (board.rows - 1)))
            flags.paste(im, series.iso2.get(code, ""),
                        name_x - flag_w, y + bar_h / 2, flag_h, opacity)

        place = str(places.get(code, int(round(p)) + 1))
        d.text((margin, ty + round(3 * s)), place, font=rank_f, fill=faint)

        vtxt = compact(value)
        d.text((chart_x + bw + round(16 * s), ty), vtxt, font=val_f, fill=faint)

    # ---- historical marker --------------------------------------------
    # Sits low and right, where the short bars leave space, so it never
    # covers the leaders the viewer is actually following.
    if event is not None:
        year_txt, label, alpha = event
        if alpha > 0.02:
            ef = theme.mono(_sz(26, 13, 40))
            lf = theme.semibold(_sz(31, 15, 46))
            cf = theme.mono_regular(_sz(18, 10, 26))
            pad_in = round(22 * s)
            tw = max(d.textlength(year_txt, font=ef),
                     d.textlength(label, font=lf))
            pic = None
            if photo is not None:
                pic_w = int(max(tw + pad_in * 2,
                                min(round(w * 0.30), round(460 * s))))
                pic = _event_photo(photo[0], pic_w - pad_in * 2)
            who_w = 0.0
            if event_countries:
                nf2 = theme.semibold(_sz(24, 12, 34))
                for code in list(event_countries)[:3]:
                    who_w += _sz(30, 14, 44) * 1.45 + round(8 * s)
                    who_w += d.textlength(
                        series.names.get(code, code).split(",")[0],
                        font=nf2) + round(18 * s)
            else:
                who_w = d.textlength("WORLDWIDE", font=theme.mono(_sz(24, 12, 34)))
            cw = round(max(tw + pad_in * 2, who_w + pad_in * 2,
                           (pic.width + pad_in * 2) if pic else 0))
            ch = round(ef.size + lf.size + _sz(30, 14, 44) + pad_in * 2.4
                       + ((pic.height + pad_in * 0.7 + cf.size * 1.4) if pic else 0))
            cx = max(margin, min(chart_x + chart_w - cw, w - margin - cw))
            # clamp into the frame: the card grew when it started naming
            # countries and ran off the bottom of a portrait render
            cy = min(chart_y + chart_h - ch - round(12 * s),
                     h - foot_h - ch - round(8 * s))
            cy = max(chart_y + round(8 * s), cy)
            card = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
            cd = ImageDraw.Draw(card)
            a = int(236 * alpha)
            cd.rounded_rectangle([0, 0, cw - 1, ch - 1], radius=round(14 * s),
                                 fill=(0x24, 0x24, 0x24, a),
                                 outline=theme.FINISHED + (int(210 * alpha),),
                                 width=max(1, round(2 * s)))
            who_h = _sz(30, 14, 44)
            ty0 = pad_in * 0.6
            if pic is not None:
                shot = pic.convert("RGBA")
                shot.putalpha(shot.getchannel("A").point(
                    lambda v: int(v * alpha)))
                card.paste(shot, (pad_in, round(pad_in * 0.7)), shot)
                cd.text((pad_in, round(pad_in * 0.7 + pic.height + 6)), photo[1],
                        font=cf, fill=theme.TEXT_FAINT + (int(255 * alpha),))
                ty0 = pad_in * 0.7 + pic.height + cf.size * 1.4 + 8
            cd.text((pad_in, ty0), year_txt, font=ef,
                    fill=theme.FINISHED + (int(255 * alpha),))
            cd.text((pad_in, ty0 + ef.size * 1.35), label, font=lf,
                    fill=theme.TEXT_PRIMARY + (int(255 * alpha),))
            wy = ty0 + ef.size * 1.35 + lf.size * 1.45
            if event_countries:
                wx = pad_in
                for code in list(event_countries)[:3]:
                    fw2 = flags.paste(card, series.iso2.get(code, ""), wx,
                                      wy + who_h / 2, who_h, alpha)
                    wx += (fw2 + round(8 * s)) if fw2 else 0
                    nm = series.names.get(code, code).split(",")[0]
                    nf2 = theme.semibold(_sz(24, 12, 34))
                    cd.text((wx, wy + (who_h - nf2.size) / 2), nm, font=nf2,
                            fill=theme.COMPARING + (int(255 * alpha),))
                    wx += d.textlength(nm, font=nf2) + round(18 * s)
            else:
                wf = theme.mono(_sz(24, 12, 34))
                cd.text((pad_in, wy + (who_h - wf.size) / 2), "WORLDWIDE",
                        font=wf, fill=theme.COMPARING + (int(255 * alpha),))
            im.paste(Image.alpha_composite(
                im.crop((cx, cy, cx + cw, cy + ch)).convert("RGBA"), card
            ).convert("RGB"), (cx, cy))

    # ---- footer -------------------------------------------------------
    ff = theme.mono_regular(round(23 * s))
    # the unit is not decoration: "6.13" means nothing without "births per woman"
    unit = f"  ·  {series.unit}" if series.unit else ""
    d.text((margin, h - round(40 * s)),
           f"{series.indicator_name}{unit}  ·  {series.source}"
           f"  ·  {series.indicator}",
           font=ff, fill=theme.TEXT_FAINT)
    return im
