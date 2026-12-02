# visrace

Renders narration-free sorting-algorithm videos for YouTube: bars, a procedurally
synthesised soundtrack, and an mp4 — from code only.

Built for a channel that cannot film and cannot record voice, so every frame and
every sample has to be generated. That constraint is also the compliance story:
there is no stock footage, no licensed music and no generative-AI footage or
voice anywhere in the output, which keeps the channel clear of YouTube's reused-
content and inauthentic-content policies and gives Content ID nothing to match.

## Requirements

Python 3.13 with `numpy` and `Pillow`, plus `ffmpeg` with `libx264` and `aac`.
No other dependencies.

## Render

```bash
# 28-second Short: three algorithms, same operations budget
python3 -m visrace.build --preset shorts --mode rounds --algos bubble,heap,quick

# long-form: all nine in a 3x3 grid
python3 -m visrace.build --preset wide --mode rounds --seconds 70 \
    --algos bubble,cocktail,gnome,insertion,selection,shell,heap,merge,quick

# fast check while iterating (8s, small frame)
python3 -m visrace.build --preset preview --out out/p.mp4
```

### Modes

- `--mode race` — everyone starts from the identical array, first to finish wins.
  Honest, but the fast algorithms finish early and their panels sit idle.
- `--mode rounds` — same operations budget; a panel that finishes takes a fresh
  array and counts rounds. Nothing on screen is ever idle, which is why it is the
  default choice for Shorts.

### Presets

| preset | size | fps | items | default length |
|---|---|---|---|---|
| `shorts` | 1080×1920 | 30 | 48 | 28s |
| `shorts-hq` | 1080×1920 | 60 | 48 | 28s |
| `wide` | 1920×1080 | 30 | 72 | 75s |
| `square` | 1080×1080 | 30 | 56 | 40s |
| `preview` | 540×960 | 24 | 36 | 8s |

Input shapes: `--shape shuffle|reverse|nearly|fewunique`.

## Upload copy

```bash
python3 -m tools.metadata --algos bubble,heap,quick --mode rounds
```

Prints title options, a description, tags, and the pre-upload policy checklist.

## How it fits together

| file | role |
|---|---|
| `visrace/algorithms.py` | nine sorts, instrumented to emit every compare and write |
| `visrace/audio.py` | turns that same event stream into a pentatonic track |
| `visrace/render.py` | Pillow frame drawing, layouts, pacing |
| `visrace/build.py` | two deterministic passes, pipes raw frames into ffmpeg |
| `tools/metadata.py` | YouTube title/description/tags |
| `plans/30-videos.md` | the content plan and the anti-template rules |

Audio and video are generated from one event stream, so the pitch you hear is the
value the bar shows — the sound is a second encoding of the data, not a backing
track.

## Colour

Colours come from a validated dark-surface palette. Bar height encodes magnitude,
so resting bars use a single-hue blue sequential ramp; the three functional states
(resting / comparing / finished) use the only trio that passes the all-pairs
colour-vision gate on this surface. Green was rejected — against the comparing
orange it scores ΔE 3.2 and is invisible to deuteranopes. Panel identity is
carried by a direct text label and position, never by colour alone.
