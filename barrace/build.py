"""Render a bar chart race to mp4.

Same two-pass shape as the sorting builder: collect the audio events first,
synthesise the track, then draw frames straight into ffmpeg. The sound is
generated from the ranking itself -- a soft tick each year, a note whenever a
bar moves up a place, pitched by the place it reached -- so, as in the sorting
videos, nothing in the audio is licensed from anyone.

    python3 -m barrace.build --years-per-second 0.4 --highlight KOR
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile

from visrace.audio import Mixer, value_to_hz
from visrace.overlays import hook as hook_overlay

from .data import explain, load, overtakes, ranking
from . import events as ev
from . import finish, narrate
from .music import bed
from .script import generate as gen_script
from .render import Board, draw_frame

PRESETS = {
    "wide": (1920, 1080, 30),
    "wide-hq": (1920, 1080, 60),
    "square": (1080, 1080, 30),
    "shorts": (1080, 1920, 30),
    "preview": (960, 540, 24),
}


def build(args) -> str:
    w, h, fps = PRESETS[args.preset]
    if args.fps:
        fps = args.fps
    series = load(args.data) if args.data else load()
    span = len(series.years) - 1
    secs = span / args.years_per_second
    race_f = max(2, round(secs * fps))
    intro_f = max(1, round(args.intro * fps))
    outro_f = max(1, round(args.outro * fps))
    total_f = intro_f + race_f + outro_f
    fade_f = max(1, round(0.4 * fps))

    title = args.title or f"{series.indicator_name.upper()} {series.years[0]}–{series.years[-1]}"
    subtitle = args.subtitle or (
        f"{explain(series)}  ·  top {args.rows} countries")

    def t_at(frame: int) -> float:
        if frame < intro_f:
            return 0.0
        if frame >= intro_f + race_f:
            return float(span)
        return span * (frame - intro_f) / race_f

    # ---------------- pass 1: audio ------------------------------------
    mixer = Mixer(total_f / fps + 1.0)
    audio_marks = [] if args.no_events else ev.load(args.data or "population.json")
    fired = set()
    prev_order, prev_year = None, None
    for f in range(total_f):
        at = f / fps
        t = t_at(f)
        vals = series.at(t)
        order = [c for c, _ in ranking(vals, args.rows)]
        if prev_order is not None:
            for code, place in overtakes(prev_order, order):
                # higher finishing place -> higher note
                mixer.add(at, value_to_hz(1.0 - place / max(1, args.rows)),
                          "swap", gain=0.5 if place else 1.0)
                if place == 0:
                    mixer.add_chime(at, gain=0.45)
        year = series.year_label(t)
        if year != prev_year and intro_f <= f < intro_f + race_f:
            mixer.add(at, value_to_hz(0.08), "cmp", gain=0.5)
        hit = ev.active(audio_marks, series.years[0] + t, args.event_hold)
        if hit and hit[0].year not in fired:
            fired.add(hit[0].year)
            mixer.add_chime(at, degrees=(0, 5, 12), gain=0.5)
        prev_order, prev_year = order, year
    duration = total_f / fps
    speech = None
    if args.narrate and narrate.available(args.voice):
        lines = gen_script(series, rows=args.rows, yps=args.years_per_second,
                           fps=fps, intro=args.intro, outro=args.outro,
                           dataset=args.data or "population.json")
        speech, bed_gain = narrate.build_track(lines, duration, name=args.voice)
    if args.music > 0:
        # under the bed the data events still read, but near-silence over a
        # slow chart was most of why a blind viewer called the first cut dull
        track = bed(duration, gain=args.music)
        if speech is not None:
            # the bed steps back while someone is talking, or the two fight
            track = track * bed_gain[:len(track)]
        mixer.buf[:len(track)] += track
    if speech is not None:
        mixer.buf[:len(speech)] += speech
    tmpdir = tempfile.mkdtemp(prefix="barrace-")
    wav = mixer.write(os.path.join(tmpdir, "track.wav"))

    # ---------------- pass 2: video ------------------------------------
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    cmd = ["ffmpeg", "-y", "-loglevel", "error",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps),
           "-i", "pipe:0", "-i", wav,
           "-c:v", "libx264", "-preset", args.x264, "-crf", str(args.crf),
           "-pix_fmt", "yuv420p", "-movflags", "+faststart",
           "-c:a", "aac", "-b:a", "192k", "-shortest", args.out]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    board = Board(rows=args.rows)
    pulse, last_year = 0.0, None
    marks = [] if args.no_events else ev.load(args.data or "population.json")
    pics = {} if (args.no_events or args.no_photos) else ev.photos()
    prev_order = None
    try:
        for f in range(total_f):
            t = t_at(f)
            vals = series.at(t)
            order = [c for c, _ in ranking(vals, len(series.codes))]
            if prev_order is not None:
                for code, _place in overtakes(prev_order[:args.rows],
                                              order[:args.rows]):
                    board.mark(code)
            board.update(order, vals)
            marker = None
            if marks:
                hit = ev.active(marks, series.years[0] + t, args.event_hold)
            shot = None
            marker_countries = ()
            if marks:
                hit = ev.active(marks, series.years[0] + t, args.event_hold)
                if hit:
                    event, alpha = hit
                    marker = (str(event.year), event.label, alpha)
                    # only name countries this dataset actually charts:
                    # pointing at one that is not on screen connects nothing,
                    # and without a name for it the card printed a raw code
                    marker_countries = tuple(
                        c for c in event.countries if c in series.names)
                    pic = pics.get(event.year)
                    if pic:
                        shot = (pic["path"], pic["credit"])
            shown_year = series.year_label(t)
            if shown_year != last_year:
                pulse, last_year = 1.0, shown_year
            else:
                pulse *= 0.82
            im = draw_frame(series, board, vals, shown_year, (w, h),
                            title, args.highlight, subtitle, order, marker,
                            marker_countries, shot, pulse, args.polish)
            if f < intro_f + fade_f and args.hook:
                a = 1.0 if f < intro_f else 1.0 - (f - intro_f) / fade_f
                im = hook_overlay(im, args.hook, a, w / 1920,
                                  tuple(args.primer.split("|")) if args.primer else ())
            if args.polish > 0:
                im = finish.polish(im, f, grain=args.polish,
                                   vignette=args.polish)
            proc.stdin.write(im.tobytes())
            prev_order = order
            if args.verbose and f % max(1, total_f // 10) == 0:
                print(f"  frame {f}/{total_f}", file=sys.stderr)
    finally:
        proc.stdin.close()
        rc = proc.wait()
    if rc != 0:
        raise SystemExit(f"ffmpeg failed with code {rc}")

    final = ranking(series.at(span), args.rows)
    print(f"wrote {args.out}  ({total_f} frames @ {fps}fps, {total_f / fps:.1f}s)")
    for i, (code, v) in enumerate(final[:5], 1):
        print(f"  {i}. {series.names[code]:20s} {v:,.0f}")
    return args.out


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="barrace.build")
    p.add_argument("--preset", default="wide", choices=sorted(PRESETS))
    p.add_argument("--data", default="")
    p.add_argument("--rows", type=int, default=12)
    p.add_argument("--years-per-second", type=float, default=0.42,
                   help="lower is slower; 0.42 gives about 2.4s per year")
    p.add_argument("--fps", type=int, default=0)
    p.add_argument("--intro", type=float, default=2.2)
    p.add_argument("--outro", type=float, default=3.0)
    p.add_argument("--highlight", default="", help="ISO3 code kept in the accent colour")
    p.add_argument("--title", default="")
    p.add_argument("--subtitle", default="")
    p.add_argument("--hook", default="")
    p.add_argument("--primer", default="")
    p.add_argument("--no-photos", action="store_true",
                   help="markers without their photographs")
    p.add_argument("--no-events", action="store_true",
                   help="hide the historical markers")
    p.add_argument("--event-hold", type=float, default=2.6,
                   help="how many data-years a marker stays on screen")
    p.add_argument("--narrate", action="store_true",
                   help="speak the generated script over the race")
    p.add_argument("--voice", default=narrate.DEFAULT_VOICE)
    p.add_argument("--polish", type=float, default=0.0,
                   help="finishing pass strength: bar gradients and shadow, "
                        "grain and vignette. 0 renders flat.")
    p.add_argument("--music", type=float, default=0.5,
                   help="gain of the generated music bed; 0 turns it off")
    p.add_argument("--crf", type=int, default=18)
    p.add_argument("--x264", default="medium")
    p.add_argument("--out", default="out/race.mp4")
    p.add_argument("--verbose", action="store_true")
    return p


def options(**overrides) -> argparse.Namespace:
    args = parser().parse_args([])
    unknown = set(overrides) - set(vars(args))
    if unknown:
        raise TypeError(f"unknown render options: {sorted(unknown)}")
    for k, v in overrides.items():
        setattr(args, k, v)
    return args


def main(argv=None):
    return build(parser().parse_args(argv))


if __name__ == "__main__":
    main()
