"""Render a thumbnail per planned ambient video, and check its number.

A thumbnail is a promise about what is inside. If the data moves and the
figure on the card no longer appears anywhere in the video, the thumbnail
has become a lie, so this refuses to render one whose number cannot be
found in the facts that video actually shows.

    python3 -m tools.ambient_thumbs
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ambient.facts import all_lines  # noqa: E402
from ambient.thumb import Thumb  # noqa: E402
from ambient.thumb import render as render_thumb  # noqa: E402

#: "797M" on the card against "797 million" in the sentence
SUFFIX = {"M": "million", "B": "billion", "T": "trillion", "K": "thousand",
          "x": "", "%": "%"}


def variants(stat: str) -> list[str]:
    out = {stat, stat.replace(",", "")}
    m = re.fullmatch(r"([\d,.]+)\s*([A-Za-z%x]*)", stat)
    if m:
        number, suffix = m.group(1), m.group(2)
        out.add(number)
        word = SUFFIX.get(suffix)
        if word:
            out.add(f"{number} {word}")
    return sorted(out, key=len, reverse=True)


def check(stat: str, theme: str | None) -> str:
    """The sentence this number comes from, or a failure."""
    for line in all_lines(theme=theme):
        for form in variants(stat):
            if form and form in line.text:
                return line.text
    raise SystemExit(
        f"thumbnail claims {stat!r} but no fact in theme {theme!r} says it")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--plan", default="plans/ambient.json")
    ap.add_argument("--out", default="out/ambient")
    args = ap.parse_args(argv)

    raw = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    for entry in raw["videos"]:
        spec = entry.get("thumb")
        if not spec:
            continue
        source = check(spec["stat"], entry.get("theme"))
        path = render_thumb(
            Thumb(stat=spec["stat"], line=spec["line"],
                  tag=spec.get("tag", ""), palette=entry.get("palette",
                                                             "midnight"),
                  seed=entry.get("seed", 20261207)),
            Path(args.out) / f"{entry['slug']}-thumb.jpg")
        print(f"{path}\n    ← {source}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
