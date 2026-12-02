"""Generate the YouTube metadata for one render.

Keeps the upload copy in the same place as the render settings, so a video and
its title/description/tags cannot drift apart.  It also stamps the two policy
lines every upload on this channel needs: what the video actually is, and the
fact that nothing in it is sampled from a third party.

    python3 -m tools.metadata --algos bubble,heap,quick --mode rounds
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from visrace.algorithms import ALGORITHMS  # noqa: E402

SHAPE_WORDS = {
    "shuffle": "a random shuffle",
    "reverse": "a perfectly reversed array",
    "nearly": "an almost-sorted array",
    "fewunique": "an array with very few unique values",
}

#: titles need a noun phrase, not a sentence fragment: "on An Almost-Sorted
#: Array" reads as a bug, which is how it first shipped
SHAPE_TITLES = {
    "shuffle": "Shuffled Input",
    "reverse": "Reversed Input",
    "nearly": "Almost-Sorted Input",
    "fewunique": "Duplicate-Heavy Input",
}

BASE_TAGS = [
    "sorting algorithms", "algorithm visualization", "computer science",
    "sorting visualized", "data structures", "programming", "coding",
    "satisfying", "sound of sorting",
]


def titles(keys, mode, items, shape):
    labels = [ALGORITHMS[k][0] for k in keys]
    short = [l.replace(" Sort", "") for l in labels]
    if mode == "rounds":
        head = f"{len(keys)} Sorting Algorithms, One Budget"
        if len(keys) <= 3:
            head = f"{' vs '.join(short)} — Same Ops Budget"
        return [
            head,
            f"Which Sort Clears the Most Arrays? ({', '.join(short)})",
            f"{short[-1]} vs {short[0]}: {items} Items, Equal Operations",
        ]
    if shape != "shuffle":
        phrase = SHAPE_TITLES[shape]
        return [
            f"{' vs '.join(short)} on {phrase}",
            f"What {SHAPE_WORDS[shape]} Does to {short[0]} Sort",
            f"{len(keys)} Sorts Race on {phrase}",
        ]
    return [
        f"{' vs '.join(short)} — Which Sort Is Fastest?",
        f"{items} Items, {len(keys)} Algorithms, One Race",
        f"Sorting Race: {', '.join(short)}",
    ]


def description(keys, mode, items, shape, seconds):
    labels = [ALGORITHMS[k] for k in keys]
    lines = []
    if mode == "rounds":
        lines.append(
            f"Every algorithm here gets exactly the same number of operations. "
            f"When one finishes its array it immediately gets a fresh one, so the "
            f"question is not who finishes first but how many {items}-item arrays "
            f"each one can clear on the same budget."
        )
    else:
        lines.append(
            f"{len(keys)} sorting algorithms, {items} items, {SHAPE_WORDS[shape]} — "
            f"and all of them start from the identical array. One operation for one "
            f"algorithm is one operation for every other, so the finish order is the "
            f"real cost difference, not an artefact of the animation."
        )
    lines.append("")
    lines.append("In this run:")
    for label, _fn, big_o in labels:
        lines.append(f"  {label} — {big_o}")
    lines.append("")
    lines.append(
        "The pitch you hear is the value being touched: a sorted array is a rising "
        "scale. The bars and the audio are generated from the same event stream, so "
        "the sound is the data, not a backing track."
    )
    lines.append("")
    lines.append(
        "Everything on screen and in the audio is rendered from original code "
        "written for this channel. No stock footage, no stock music, no licensed "
        "samples, no generative-AI footage or voice."
    )
    lines.append("")
    lines.append("#sorting #algorithms #computerscience #programming")
    return "\n".join(lines)


def tags(keys, mode):
    out = list(BASE_TAGS)
    for k in keys:
        out.append(ALGORITHMS[k][0].lower())
        out.append(k + " sort")
    if mode == "rounds":
        out.append("algorithm comparison")
    # YouTube counts the tag field in characters; keep well inside 500
    seen, kept, total = set(), [], 0
    for t in out:
        if t in seen:
            continue
        if total + len(t) + 1 > 480:
            break
        seen.add(t)
        kept.append(t)
        total += len(t) + 1
    return kept


CHECKLIST = """Before uploading, confirm:
  [ ] This video asks a different question from the last one (not the same
      template with different inputs). The inauthentic-content policy is
      judged across the channel, not per video.
  [ ] 'Altered or synthetic content' disclosure in YouTube Studio: NOT needed.
      Nothing here is realistic synthetic imagery of people, places or events.
  [ ] Audio is the generated track only. No third-party music was added.
  [ ] Thumbnail is a frame from this render, not a borrowed image.
"""


def build(args):
    keys = [k.strip() for k in args.algos.split(",") if k.strip()]
    for k in keys:
        if k not in ALGORITHMS:
            raise SystemExit(f"unknown algorithm {k!r}")
    data = {
        "titles": titles(keys, args.mode, args.items, args.shape),
        "description": description(keys, args.mode, args.items, args.shape,
                                   args.seconds),
        "tags": tags(keys, args.mode),
    }
    if args.json:
        return json.dumps(data, indent=2, ensure_ascii=False)
    parts = ["TITLE OPTIONS", "-------------"]
    for i, t in enumerate(data["titles"], 1):
        parts.append(f"{i}. {t}   ({len(t)} chars)")
    parts += ["", "DESCRIPTION", "-----------", data["description"],
              "", "TAGS", "----", ", ".join(data["tags"]),
              "", "CHECKLIST", "---------", CHECKLIST]
    return "\n".join(parts)


def main(argv=None):
    p = argparse.ArgumentParser(prog="tools.metadata")
    p.add_argument("--algos", default="bubble,heap,quick")
    p.add_argument("--mode", default="race", choices=["race", "rounds"])
    p.add_argument("--items", type=int, default=48)
    p.add_argument("--shape", default="shuffle",
                   choices=["shuffle", "reverse", "nearly", "fewunique"])
    p.add_argument("--seconds", type=float, default=28.0)
    p.add_argument("--json", action="store_true")
    p.add_argument("--out", default="")
    args = p.parse_args(argv)
    text = build(args)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"wrote {args.out}")
    else:
        print(text)


if __name__ == "__main__":
    main()
