# visrace

Renders narration-free sorting-algorithm videos for YouTube — frames, soundtrack
and thumbnail — entirely from code.

Built for a channel that can neither film nor record voice, so every pixel and
every sample has to be generated. That constraint is also the compliance story:
there is no stock footage, no stock music, no licensed samples and no
generative-AI footage or voice anywhere in the output. Content ID has nothing to
match, and the channel stays clear of YouTube's reused-content rules.

The risk that remains is the one that actually takes channels down — *inauthentic
content*, judged across a whole channel, whose pattern is one template re-run
with different inputs. A pipeline that can render thirty videos in an afternoon
drifts into that by default, so the plan is declarative and
[linted](#the-plan-gate) before anything renders.

## Requirements

Python 3.13 with `numpy` and `Pillow`; `ffmpeg` with `libx264` and `aac`;
`pytest` to run the suite. Nothing else.

## Narration

Speech is synthesised in this container by Piper, so there is no API key, no
per-video cost and nothing leaves the machine. The model weights are a
download rather than a dependency, and they stay out of git:

```bash
pip install piper-tts
python3 -m piper.download_voices --data-dir voices en_US-ryan-high
python3 -m barrace.build --narrate --voice en_US-ryan-high ...
```

`--narrate` speaks the script `barrace/script.py` generates for that episode
and lays each line at its timestamp; the music bed is ducked underneath it.
Without a voice model present the flag is ignored and the render is silent.

## Render one video

```bash
# 28-second Short: three algorithms on one operations budget
python3 -m visrace.build --preset shorts --mode rounds --algos bubble,heap,quick \
    --hook "Same number of operations. Who sorts more arrays?"

# long-form: all nine in a 3x3 grid
python3 -m visrace.build --preset wide --mode rounds --seconds 70 \
    --algos bubble,cocktail,gnome,insertion,selection,shell,heap,merge,quick

# fast check while iterating
python3 -m visrace.build --preset preview --out out/p.mp4
```

### Modes

- `--mode race` — everyone starts from the identical array; first to finish wins.
  Honest, but the fast algorithms finish early and their panels sit idle.
- `--mode rounds` — same operations budget; a panel that finishes takes a fresh
  array and counts rounds. Nothing on screen is ever idle, which is why Shorts
  default to it.
- `--blind` — panels are labelled A/B/C and the names are revealed only on the
  closing card. The "name it from the sound" format.

### Presets

| preset | size | fps | items | default length |
|---|---|---|---|---|
| `shorts` | 1080×1920 | 30 | 48 | 28s |
| `shorts-hq` | 1080×1920 | 60 | 48 | 28s |
| `wide` | 1920×1080 | 30 | 72 | 75s |
| `square` | 1080×1080 | 30 | 56 | 40s |
| `preview` | 540×960 | 24 | 36 | 8s |

Input shapes: `--shape shuffle|reverse|nearly|fewunique`. The subtitle names
whichever one is on screen.

### The opening card

`--hook` puts the episode's question full-frame over the opening freeze, above
two rule lines that say what a bar is and what "done" looks like. The question
on its own only reads to someone who already knows what a sorting visualisation
is; everyone else sees bars twitching and scrolls past, which is most of the
audience. `--primer "line one|line two"` replaces the rule lines and
`--no-primer` drops them. `--outro` sets the length of the closing standings
card (`0` disables it).

## Render the plan

`plans/episodes.json` defines thirty episodes declaratively: the question each
one asks, its title, and its exact render settings. `upload_order` is the
publishing sequence — the catalogue is grouped by axis for reading, but that
grouping must never be the upload order.

```bash
python3 -m tools.batch --all --dry-run        # what would render, in order
python3 -m tools.batch --ids a1,b1 --workers 3
python3 -m tools.batch --axis sound
python3 -m tools.batch --all --skip-existing
```

Each episode produces `out/episodes/<id>/<id>.{mp4,txt,png}` — video, upload copy
and thumbnail. Renders over 300 seconds are skipped unless you pass
`--include-long`; the one-hour ambient episode is an overnight job, not part of a
batch.

## The plan gate

```bash
python3 -m tools.lint_plan            # also runs automatically before a batch
python3 -m tools.lint_plan --strict
```

`tools/batch.py` refuses to render a plan that does not lint. The linter checks
the things you cannot eyeball across thirty entries:

- two episodes with **identical render settings** — the same video twice
- **duplicate or near-duplicate questions** (token overlap)
- **questions too generic to distinguish an episode** — "Which sort is fastest?"
  is a template slot, not a question, and it is also too thin for the similarity
  check to compare, so it is rejected on its own
- an **upload order** that is missing, incomplete, or runs the same axis more
  than twice in a row
- titles over YouTube's 100-character limit, unknown algorithms, bad presets

`tests/test_plan.py` feeds the linter deliberately broken plans, because a gate
that never fails anything is theatre.

## Upload copy and thumbnails

```bash
python3 -m tools.metadata --algos bubble,heap,quick --mode rounds
python3 -m tools.metadata --algos bubble,heap,quick --lang ko
python3 -m tools.thumbnail --algos quick,merge --headline "QUICK SORT'S WORST CASE"
```

Metadata prints title options, a description, tags inside the 500-character cap,
and the pre-upload checklist. Thumbnails are 1280×720 and draw real partially
sorted states from the same traces as the video, so the card is not a mock-up.

### One video, two languages

With no narration there is nothing to dub and nothing to re-cut, so a second
language costs a title, a description and a tag list. That is the whole reason
the format is worth its constraints. A batch writes `<id>.txt` (English) and
`<id>.ko.txt` (Korean) next to each render; both go into the same video under
Studio's Subtitles / Languages, against one channel rather than two — splitting
the channel would split the watch hours that the Partner Program counts.

The video itself stays in English. Algorithm names are read in English by
Korean developers anyway, and the on-screen text is deliberately small: a title,
a subtitle, the rule lines and the standings.

## Tests

```bash
python3 -m pytest tests/ -q      # 251 tests, about 20s
make check                       # lint the plan, then run the suite
```

The end-to-end tests shell out to ffmpeg and ffprobe. They are the slow ones and
the only ones that prove the pipeline produces a playable file with sound in it.

## How it fits together

| file | role |
|---|---|
| `visrace/algorithms.py` | nine sorts, instrumented to emit every compare and write |
| `visrace/audio.py` | turns that same event stream into a pentatonic track |
| `visrace/render.py` | Pillow frame drawing, layouts, pacing |
| `visrace/overlays.py` | opening hook card, closing standings card |
| `visrace/build.py` | two deterministic passes, pipes raw frames into ffmpeg |
| `tools/batch.py` | renders episodes from the plan, gated on the linter |
| `tools/lint_plan.py` | the anti-template checks |
| `tools/metadata.py` | YouTube title/description/tags |
| `tools/thumbnail.py` | 1280×720 cards |
| `plans/episodes.json` | the thirty episodes and the upload order |
| `plans/30-videos.md` | the strategy behind them |

Audio and video are generated from one event stream, so the pitch you hear is the
value the bar shows — the sound is a second encoding of the data, not a backing
track.

## Colour

Colours come from a validated dark-surface palette. Bar height encodes magnitude,
so resting bars use a single-hue blue sequential ramp; the three functional
states (resting / comparing / finished) use the only trio that passes the
all-pairs colour-vision gate on this surface. Green was rejected — against the
comparing orange it scores ΔE 3.2 and is invisible to deuteranopes. Panel
identity is carried by a direct text label and position, never by colour alone.
