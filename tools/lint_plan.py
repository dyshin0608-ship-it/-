"""Check the episode plan for the failure mode that gets channels demonetised.

YouTube judges inauthentic content across a channel, not per video, and the
pattern it penalises is one template re-run with different inputs. That is
exactly the shape a generated-video pipeline drifts into, and it is not
something you can eyeball across thirty entries -- so it is checked here.

    python3 -m tools.lint_plan            # lint the shipped plan
    python3 -m tools.lint_plan --strict   # treat warnings as failures

Exits non-zero when a check fails, so it can gate a batch render.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Dict, List, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from visrace.algorithms import ALGORITHMS  # noqa: E402
from visrace.build import PRESETS  # noqa: E402

PLAN = Path(__file__).resolve().parent.parent / "plans" / "episodes.json"

MODES = {"race", "rounds"}
SHAPES = {"shuffle", "reverse", "nearly", "fewunique"}
FORMATS = {"short", "long", "ambient"}

#: words too common in this subject to count as distinguishing
STOP = {
    "the", "a", "an", "is", "are", "does", "do", "of", "and", "or", "in", "on",
    "at", "to", "it", "its", "that", "this", "what", "which", "who", "how",
    "why", "sort", "sorts", "sorting", "algorithm", "algorithms", "array",
    "arrays", "items", "one", "two", "three", "you", "not", "can", "here",
    "from", "with", "vs", "than", "same", "still", "even", "actually", "their",
    "them", "all", "there", "when", "where", "did", "will", "would", "just",
    "very", "much", "many", "any", "here's", "look", "like", "see", "watch",
}

#: below this a question is a template slot, not a question: "Which sort is
#: fastest?" says nothing that another episode could not also say.
MIN_CONTENT_WORDS = 3

TITLE_MAX = 100          # YouTube's hard limit
SIMILAR_FAIL = 0.60      # Jaccard above this means "the same video twice"
SIMILAR_WARN = 0.45
MAX_AXIS_RUN = 2         # consecutive episodes from one axis, in plan order
MIN_LONG_SHARE = 0.25    # watch hours come from long-form, not Shorts


def tokens(text: str) -> set:
    words = re.findall(r"[a-z0-9^]+", text.lower())
    return {w for w in words if w not in STOP and len(w) > 1}


def jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def fingerprint(render: Dict) -> Tuple:
    """What actually makes two renders the same video with different labels."""
    return (
        render.get("preset"),
        render.get("mode"),
        tuple(render.get("algos", [])),
        render.get("items"),
        render.get("shape"),
        bool(render.get("blind", False)),
    )


class Report:
    def __init__(self):
        self.errors: List[str] = []
        self.warnings: List[str] = []

    def error(self, msg: str) -> None:
        self.errors.append(msg)

    def warn(self, msg: str) -> None:
        self.warnings.append(msg)


def lint(plan: Dict) -> Report:
    r = Report()
    eps = plan.get("episodes", [])
    if not eps:
        r.error("plan has no episodes")
        return r

    # ---- schema ---------------------------------------------------------
    for e in eps:
        eid = e.get("id", "<no id>")
        for field in ("id", "axis", "format", "question", "title", "render"):
            if not e.get(field):
                r.error(f"{eid}: missing field {field!r}")
        if e.get("format") and e["format"] not in FORMATS:
            r.error(f"{eid}: format {e['format']!r} not in {sorted(FORMATS)}")
        rd = e.get("render", {})
        if rd.get("preset") not in PRESETS:
            r.error(f"{eid}: preset {rd.get('preset')!r} not in {sorted(PRESETS)}")
        if rd.get("mode", "race") not in MODES:
            r.error(f"{eid}: mode {rd.get('mode')!r} not in {sorted(MODES)}")
        if rd.get("shape", "shuffle") not in SHAPES:
            r.error(f"{eid}: shape {rd.get('shape')!r} not in {sorted(SHAPES)}")
        for k in rd.get("algos", []):
            if k not in ALGORITHMS:
                r.error(f"{eid}: unknown algorithm {k!r}")
        if not rd.get("algos"):
            r.error(f"{eid}: render has no algos")
        if len(e.get("title", "")) > TITLE_MAX:
            r.error(f"{eid}: title is {len(e['title'])} chars, over YouTube's "
                    f"{TITLE_MAX}")
        if e.get("question", "").strip().lower() == e.get("title", "").strip().lower():
            r.error(f"{eid}: question and title are identical")

    # ---- uniqueness -----------------------------------------------------
    for field in ("id", "question", "title"):
        dupes = [v for v, c in Counter(
            (e.get(field) or "").strip().lower() for e in eps).items() if c > 1 and v]
        for v in dupes:
            r.error(f"duplicate {field}: {v!r}")

    seen: Dict[Tuple, str] = {}
    for e in eps:
        fp = fingerprint(e.get("render", {}))
        if fp in seen:
            r.error(f"{e['id']}: identical render settings to {seen[fp]} "
                    f"-- this is the same video twice ({fp})")
        else:
            seen[fp] = e["id"]

    # ---- "is it really a different question?" ---------------------------
    # Stopword-stripping makes short questions collapse to one or two words,
    # which also defeats the similarity check below -- so thin questions are
    # rejected outright rather than quietly compared.
    for e in eps:
        content = tokens(e.get("question", ""))
        if len(content) < MIN_CONTENT_WORDS:
            r.error(f"{e['id']}: question is too generic to tell this episode "
                    f"apart ({len(content)} distinguishing word(s): "
                    f"{sorted(content) or 'none'}) -- {e.get('question', '')!r}")

    for i, a in enumerate(eps):
        for b in eps[i + 1:]:
            score = jaccard(tokens(a.get("question", "")),
                            tokens(b.get("question", "")))
            if score >= SIMILAR_FAIL:
                r.error(f"{a['id']} and {b['id']}: questions {score:.0%} alike "
                        f"-- rewrite one to ask something else")
            elif score >= SIMILAR_WARN:
                r.warn(f"{a['id']} and {b['id']}: questions {score:.0%} alike")
            tscore = jaccard(tokens(a.get("title", "")), tokens(b.get("title", "")))
            if tscore >= SIMILAR_FAIL:
                r.error(f"{a['id']} and {b['id']}: titles {tscore:.0%} alike")

    # ---- upload-order variety -------------------------------------------
    # The catalogue is grouped by axis for reading; the publishing sequence is
    # what a viewer (and the policy) actually sees, so that is what is checked.
    ids = [e.get("id") for e in eps]
    axis_of = {e.get("id"): e.get("axis") for e in eps}
    order = plan.get("upload_order")
    if order is None:
        r.error("plan has no upload_order; the catalogue order is grouped by "
                "axis and must not be the publishing order")
        order = ids
    else:
        if sorted(order) != sorted(ids):
            missing = sorted(set(ids) - set(order))
            extra = sorted(set(order) - set(ids))
            if missing:
                r.error(f"upload_order is missing episode(s): {missing}")
            if extra:
                r.error(f"upload_order names unknown episode(s): {extra}")
        if len(order) != len(set(order)):
            r.error("upload_order repeats an episode")

    run, prev = 1, None
    for eid in order:
        ax = axis_of.get(eid)
        if ax == prev:
            run += 1
            if run > MAX_AXIS_RUN:
                r.error(f"{eid}: {run} episodes in a row from axis {prev!r} "
                        f"in the upload order -- interleave them")
        else:
            run, prev = 1, ax

    # ---- the watch-hour requirement is met by long-form, not Shorts -----
    longish = sum(1 for e in eps if e.get("format") in ("long", "ambient"))
    share = longish / len(eps)
    if share < MIN_LONG_SHARE:
        r.warn(f"only {share:.0%} of episodes are long-form; watch hours come "
               f"from long-form, so aim for {MIN_LONG_SHARE:.0%}+")

    return r


def main(argv=None):
    p = argparse.ArgumentParser(prog="tools.lint_plan")
    p.add_argument("--plan", default=str(PLAN))
    p.add_argument("--strict", action="store_true",
                   help="exit non-zero on warnings too")
    args = p.parse_args(argv)

    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    r = lint(plan)
    n = len(plan.get("episodes", []))

    for w in r.warnings:
        print(f"WARN   {w}")
    for e in r.errors:
        print(f"ERROR  {e}")

    if r.errors:
        print(f"\nFAILED: {len(r.errors)} error(s), {len(r.warnings)} warning(s) "
              f"across {n} episodes")
        return 1
    if r.warnings and args.strict:
        print(f"\nFAILED (strict): {len(r.warnings)} warning(s) across {n} episodes")
        return 1
    print(f"\nOK: {n} episodes, {len(r.warnings)} warning(s). "
          f"Every episode asks a distinct question and renders different settings.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
