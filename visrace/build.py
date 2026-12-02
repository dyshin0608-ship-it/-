"""Build a finished mp4 from algorithm traces.

Two deterministic passes over the same traces: the first collects the audio
events frame by frame and synthesises the track, the second renders the frames
and pipes them straight into ffmpeg as raw video.  No intermediate PNGs, so a
30-second Short renders in one process.

    python3 -m visrace.build --preset shorts --algos bubble,heap,quick
"""

from __future__ import annotations

import argparse
import os
import random
import subprocess
import sys
import tempfile
from typing import List, Sequence

from .algorithms import ALGORITHMS, Trace
from .audio import Mixer, pick_voices, value_to_hz
from .render import Runner, draw_frame, grid_layout, stack_layout

PRESETS = {
    # name:      (w,    h,    fps, items, seconds, layout, cols)
    "shorts":    (1080, 1920, 30,  48,    28.0,    "stack", 1),
    "shorts-hq": (1080, 1920, 60,  48,    28.0,    "stack", 1),
    "wide":      (1920, 1080, 30,  72,    75.0,    "grid",  3),
    "square":    (1080, 1080, 30,  56,    40.0,    "grid",  2),
    "preview":   (540,  960,  24,  36,    8.0,     "stack", 1),
}


def make_data(n: int, seed: int, shape: str = "shuffle") -> List[int]:
    rng = random.Random(seed)
    data = list(range(1, n + 1))
    if shape == "shuffle":
        rng.shuffle(data)
    elif shape == "reverse":
        data.reverse()
    elif shape == "nearly":
        for _ in range(max(2, n // 12)):
            i, j = rng.randrange(n), rng.randrange(n)
            data[i], data[j] = data[j], data[i]
    elif shape == "fewunique":
        data = [rng.choice(range(1, max(4, n // 8) + 1)) * (n // max(4, n // 8))
                for _ in range(n)]
    else:
        raise SystemExit(f"unknown shape: {shape}")
    return data


def plan(traces: Sequence[Trace], fps: int, seconds: float,
         intro: float, hold: float) -> tuple[int, int, int, float]:
    """Return (intro_frames, work_frames, hold_frames, events_per_frame).

    The rate is fractional on purpose: rounding it up to a whole number made
    the slowest algorithm finish a third of the way into the video and left
    the rest of the runtime as dead air.
    """
    intro_f = max(1, round(intro * fps))
    hold_f = max(1, round(hold * fps))
    work_f = max(1, round(seconds * fps) - intro_f - hold_f)
    longest = max(len(t) for t in traces)
    return intro_f, work_f, hold_f, longest / work_f


def build(args) -> str:
    w, h, fps, items, seconds, layout_kind, cols = PRESETS[args.preset]
    if args.items:
        items = args.items
    if args.seconds:
        seconds = args.seconds
    if args.fps:
        fps = args.fps

    keys = [k.strip() for k in args.algos.split(",") if k.strip()]
    for k in keys:
        if k not in ALGORITHMS:
            raise SystemExit(f"unknown algorithm {k!r}; choose from {', '.join(ALGORITHMS)}")

    data = make_data(items, args.seed, args.shape)
    traces = [Trace(k, data) for k in keys]
    for t in traces:
        assert t.final == sorted(data), f"{t.key} did not sort correctly"

    layout = (stack_layout(w, h, len(traces)) if layout_kind == "stack"
              else grid_layout(w, h, len(traces), cols))
    intro_f, work_f, hold_f, spf = plan(traces, fps, seconds, args.intro, args.hold)
    total_f = intro_f + work_f + hold_f
    n_max = max(data)

    rounds_mode = args.mode == "rounds"
    title = args.title or ("WHO SORTS THE MOST?" if rounds_mode
                           else "WHICH SORT IS FASTEST?")
    subtitle = args.subtitle or (
        f"{items} items · same ops budget · fresh array when one finishes"
        if rounds_mode else
        f"{items} items · identical shuffle · {spf:.1f} ops per frame")

    def next_trace(r_idx: int, round_no: int) -> Trace:
        fresh = make_data(items, args.seed + round_no * 7919 + r_idx, args.shape)
        return Trace(keys[r_idx], fresh)
    footnote = args.footnote or "pitch = value · sound and bars generated from the same events"

    # ---------------- pass 1: audio -------------------------------------
    runners = [Runner(t) for t in traces]
    mixer = Mixer(total_f / fps + 1.0)
    rank = 0
    for f in range(total_f):
        at = f / fps
        if f < intro_f or f >= intro_f + work_f:
            continue
        for ri, r in enumerate(runners):
            was_done = r.finished
            evs = r.step(r.take(spf))
            if not was_done and r.finished:
                mixer.add_chime(at, gain=0.55)
                if rounds_mode:
                    r.rounds += 1
                    r.load(next_trace(ri, r.rounds))
                else:
                    rank += 1
                    r.rank = rank
            for k, ev in enumerate(pick_voices(evs, args.voices)):
                idx = ev[1]
                val = r.array[idx] if 0 <= idx < len(r.array) else 1
                mixer.add(at + k * 0.006, value_to_hz((val - 1) / max(1, n_max - 1)),
                          ev[0], gain=1.0 / max(1, len(runners)) ** 0.5)
    tmpdir = tempfile.mkdtemp(prefix="visrace-")
    wav = mixer.write(os.path.join(tmpdir, "track.wav"))

    # ---------------- pass 2: video -------------------------------------
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps),
        "-i", "pipe:0",
        "-i", wav,
        "-c:v", "libx264", "-preset", args.preset_x264, "-crf", str(args.crf),
        "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        "-c:a", "aac", "-b:a", "192k",
        "-shortest", args.out,
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    runners = [Runner(t) for t in traces]
    rank = 0
    try:
        for f in range(total_f):
            if intro_f <= f < intro_f + work_f:
                for ri, r in enumerate(runners):
                    was_done = r.finished
                    r.step(r.take(spf))
                    if not was_done and r.finished:
                        if rounds_mode:
                            r.rounds += 1
                            r.flash = 1.0
                            r.load(next_trace(ri, r.rounds))
                        else:
                            rank += 1
                            r.rank = rank
            elif f >= intro_f + work_f and not rounds_mode:
                for r in runners:
                    if r.finished and not r.rank:
                        rank += 1
                        r.rank = rank
            for r in runners:
                r.cool()
            elapsed = min(1.0, max(0.0, (f - intro_f) / max(1, work_f)))
            im = draw_frame(layout, runners, title, subtitle, footnote, n_max,
                            elapsed, args.mode)
            proc.stdin.write(im.tobytes())
            if args.verbose and f % max(1, total_f // 10) == 0:
                print(f"  frame {f}/{total_f}", file=sys.stderr)
    finally:
        proc.stdin.close()
        rc = proc.wait()
    if rc != 0:
        raise SystemExit(f"ffmpeg failed with code {rc}")

    print(f"wrote {args.out}  ({total_f} frames @ {fps}fps, {total_f/fps:.1f}s, "
          f"{spf:.2f} events/frame)")
    if rounds_mode:
        for r in sorted(runners, key=lambda r: -r.rounds):
            print(f"  {r.trace.label:18s} {r.rounds} arrays sorted  ({r.ops:,} events)")
    else:
        for r in sorted(runners, key=lambda r: r.rank or 99):
            print(f"  #{r.rank or '-'}  {r.trace.label:18s} {len(r.trace):7,d} events "
                  f"({r.trace.comparisons:,} cmp / {r.trace.writes:,} writes)")
    return args.out


def main(argv=None):
    p = argparse.ArgumentParser(prog="visrace.build")
    p.add_argument("--preset", default="shorts", choices=sorted(PRESETS))
    p.add_argument("--algos", default="bubble,heap,quick")
    p.add_argument("--items", type=int, default=0)
    p.add_argument("--seconds", type=float, default=0.0)
    p.add_argument("--fps", type=int, default=0)
    p.add_argument("--seed", type=int, default=20261202)
    p.add_argument("--mode", default="race", choices=["race", "rounds"],
                   help="race: first to finish wins. rounds: a finished panel "
                        "takes a fresh array, so no panel ever sits idle.")
    p.add_argument("--shape", default="shuffle",
                   choices=["shuffle", "reverse", "nearly", "fewunique"])
    p.add_argument("--intro", type=float, default=0.8)
    p.add_argument("--hold", type=float, default=2.2)
    p.add_argument("--voices", type=int, default=2)
    p.add_argument("--title", default="")
    p.add_argument("--subtitle", default="")
    p.add_argument("--footnote", default="")
    p.add_argument("--crf", type=int, default=18)
    p.add_argument("--preset-x264", default="medium")
    p.add_argument("--out", default="out/race.mp4")
    p.add_argument("--verbose", action="store_true")
    return build(p.parse_args(argv))


if __name__ == "__main__":
    main()
