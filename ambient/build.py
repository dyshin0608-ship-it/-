"""Render a long-form ambient video: drifting field, procedural bed, text.

Python draws at half size and ffmpeg does the enlarge, the text and the
encode, because every one of those is far cheaper in C. Frames are generated
at a low rate and ffmpeg duplicates them up to the output rate; near-static
duplicated frames cost x264 almost nothing.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import textwrap
from dataclasses import dataclass, field, fields
from pathlib import Path

from . import sound
from .visual import Field

#: what Python draws; ffmpeg scales this to OUT
DRAW = (960, 540)
OUT = (1920, 1080)
GEN_FPS = 10
OUT_FPS = 30


@dataclass
class Card:
    """A line of text burned on screen over a window of time."""
    at: float
    text: str
    hold: float = 11.0
    fade: float = 2.5
    size: int = 46
    y: str = "h*0.80-text_h"
    bold: bool = False
    #: characters per line. Long sentences must wrap: at 46px a 92-character
    #: line is wider than a 1920 frame.
    wrap: int = 46

    def lines(self) -> list[str]:
        return textwrap.wrap(self.text, width=self.wrap) or [self.text]

    def filter(self, index: int, tmp: Path) -> str:
        path = tmp / f"card{index}.txt"
        path.write_text("\n".join(self.lines()) + "\n", encoding="utf-8")
        a, h, f = self.at, self.hold, self.fade
        end = a + f + h + f
        alpha = (f"if(lt(t-{a},{f}),(t-{a})/{f},"
                 f"if(lt(t-{a},{f + h}),1,({end}-t)/{f}))")
        font = _fontfile(self.bold)
        return (
            # expansion=none: drawtext reads % as a strftime directive, and
            # a third of these lines are percentages. Without this, ffmpeg
            # warns "Stray %" and mangles the text on screen.
            f"drawtext=fontfile='{font}':textfile='{path}':expansion=none"
            f":fontsize={self.size}:fontcolor=white@1:alpha='{alpha}'"
            f":x=(w-text_w)/2:y={self.y}"
            f":text_align=C:line_spacing={max(6, self.size // 4)}"
            f":shadowcolor=black@0.55:shadowx=0:shadowy=3"
            f":enable='between(t,{a},{end})'"
        )


def _fontfile(bold: bool) -> str:
    names = (["DejaVuSans-Bold.ttf"] if bold else ["DejaVuSans.ttf"])
    for d in ("/usr/share/fonts/truetype/dejavu",
              "/usr/share/fonts/truetype/liberation"):
        for n in names:
            p = Path(d) / n
            if p.exists():
                return str(p)
    raise RuntimeError("no font found for drawtext")


@dataclass
class Plan:
    slug: str
    title: str
    subtitle: str = ""
    palette: str = "midnight"
    duration: float = 600.0
    seed: int = 20261207
    drift: float = 1.0
    brightness: float = 1.0
    #: which group of facts this upload is about; None uses all of them
    theme: str | None = None
    cards: list[Card] = field(default_factory=list)

    @classmethod
    def from_dict(cls, raw: dict) -> "Plan":
        """Build a plan, ignoring keys that are not render settings.

        A plan entry also carries upload copy - the YouTube title, the
        thumbnail spec - which belongs beside the render settings but is
        not one. Dropping them here keeps every caller from having to
        know which keys are which.
        """
        known = {f.name for f in fields(cls)} - {"cards"}
        cards = [Card(**c) for c in raw.get("cards", [])]
        return cls(**{k: v for k, v in raw.items() if k in known},
                   cards=cards)

    def opening(self) -> list[Card]:
        """The title card, plus the subtitle beneath it."""
        out = [Card(at=1.5, text=self.title, hold=9.5, fade=2.5, size=84,
                    y="(h-text_h)/2-h*0.05", bold=True, wrap=26)]
        if self.subtitle:
            out.append(Card(at=3.0, text=self.subtitle, hold=7.6, fade=2.4,
                            size=38, y="h*0.64", wrap=52))
        return out


def fact_cards(duration: float, seed: int = 20261207, start: float = 46.0,
               tail: float = 40.0, hold: float = 11.0,
               theme: str | None = None) -> list[Card]:
    """Space every verified fact evenly across the running time.

    The order is shuffled per video so two uploads built from the same pool
    do not read as the same list, and the gap is derived from the duration
    rather than fixed: a three hour video shows a line every few minutes,
    a ten minute one every minute.
    """
    from .facts import all_lines

    lines = [l.text for l in all_lines(theme=theme)]
    if not lines:
        return []
    rng = __import__("random").Random(seed)
    rng.shuffle(lines)
    span = max(0.0, duration - start - tail)
    gap = span / max(1, len(lines) - 1) if len(lines) > 1 else 0.0
    # never crowd: if the pool would run faster than a card every 40s, thin it
    if gap and gap < 40.0:
        keep = max(1, int(span // 40.0) + 1)
        lines = lines[:keep]
        gap = span / max(1, len(lines) - 1)
    return [Card(at=start + i * gap, text=t, hold=hold)
            for i, t in enumerate(lines)]


def _filtergraph(plan: Plan, tmp: Path) -> str:
    # Everything expensive runs while the stream is still at GEN_FPS; the
    # frame duplication to OUT_FPS is the last step, so drawtext and noise do
    # a third of the work they would after it.
    steps = [f"scale={OUT[0]}:{OUT[1]}:flags=bicubic"]
    for i, card in enumerate(plan.opening() + plan.cards):
        steps.append(card.filter(i, tmp))
    # a little grain stops large flat gradients from banding after encode
    steps.append("noise=alls=4:allf=u")
    steps.append(f"fps={OUT_FPS}")
    steps.append("format=yuv420p")
    return ",".join(steps)


def render(plan: Plan, out_dir: Path, audio: Path | None = None,
           progress_every: float = 60.0) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="amb-"))
    try:
        wav = audio or (tmp / "bed.wav")
        if audio is None:
            print(f"  음악 {plan.duration / 60:.0f}분 생성 중...", flush=True)
            sound.write(wav, plan.duration, seed=plan.seed,
                        )
        target = out_dir / f"{plan.slug}.mp4"
        cmd = [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "rawvideo", "-pix_fmt", "rgb24",
            "-s", f"{DRAW[0]}x{DRAW[1]}", "-r", str(GEN_FPS), "-i", "-",
            "-i", str(wav),
            "-filter_complex", f"[0:v]{_filtergraph(plan, tmp)}[v]",
            "-map", "[v]", "-map", "1:a",
            "-c:v", "libx264", "-preset", "veryfast", "-tune", "stillimage",
            "-crf", "22", "-g", str(OUT_FPS * 10), "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
            "-movflags", "+faststart", "-shortest", str(target),
        ]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE,
                                stderr=subprocess.PIPE)
        fld = Field(size=DRAW, palette=plan.palette, seed=plan.seed,
                    drift=plan.drift)
        total = int(plan.duration * GEN_FPS)
        step = max(1, int(progress_every * GEN_FPS))
        assert proc.stdin is not None
        for i in range(total):
            proc.stdin.write(fld.frame(i / GEN_FPS).tobytes())
            if i and i % step == 0:
                print(f"  프레임 {i:,}/{total:,} ({100 * i / total:.0f}%)",
                      flush=True)
        proc.stdin.close()
        err = (proc.stderr.read().decode("utf-8", "replace")
               if proc.stderr else "")
        if proc.wait() != 0:
            raise RuntimeError(f"ffmpeg failed:\n{err}")
        # A warning here is not cosmetic: drawtext drops the rest of a line
        # after a directive it cannot expand, so the claim on screen would
        # be a truncated half-sentence.
        if "Stray %" in err or "Invalid" in err:
            raise RuntimeError(f"ffmpeg mangled the text:\n{err}")
        return target
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="render a long-form ambient video")
    ap.add_argument("plan", help="path to a plan json, or a slug inside it")
    ap.add_argument("--only", help="render just this slug")
    ap.add_argument("--minutes", type=float, help="override the duration")
    ap.add_argument("--out", default="out/ambient")
    args = ap.parse_args(argv)

    raw = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    plans = [Plan.from_dict(p) for p in raw["videos"]]
    if args.only:
        plans = [p for p in plans if p.slug == args.only]
        if not plans:
            print(f"no plan named {args.only}", file=sys.stderr)
            return 1
    for p in plans:
        if args.minutes:
            p.duration = args.minutes * 60.0
        if not p.cards:
            p.cards = fact_cards(p.duration, seed=p.seed, theme=p.theme)
        print(f"[{p.slug}] {p.title}  ({p.duration / 60:.0f}분, "
              f"카드 {len(p.cards)}장)")
        path = render(p, Path(args.out))
        mb = path.stat().st_size / 1e6
        print(f"  → {path}  {mb:.0f}MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
