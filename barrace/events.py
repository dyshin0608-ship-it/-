"""Historical markers shown as the race passes their year.

The first cuts answered questions nobody had asked: a ranking of the largest
economies tells a viewer what they already know. A marker at 2008 turns the
same footage into "what did the crash do to these countries" -- the chart
stops being a leaderboard and starts being a record of something.

The labels say what happened and when. They do not claim to explain any
particular country's line; the viewer connects the two, which is the part
that makes them watch.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Sequence

PLAN = Path(__file__).resolve().parent.parent / "plans" / "events.json"


@dataclass(frozen=True)
class Event:
    year: int
    label: str
    scope: Sequence[str]


def load(dataset: str = "", path: Path = PLAN) -> List[Event]:
    """Events relevant to a dataset, oldest first.

    `dataset` is the data file's stem, e.g. "gdp"; an empty scope means the
    event applies everywhere.
    """
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    key = Path(dataset).stem if dataset else ""
    out = []
    for e in raw["events"]:
        scope = e.get("scope") or []
        if not key or not scope or key in scope:
            out.append(Event(int(e["year"]), e["label"], tuple(scope)))
    return sorted(out, key=lambda e: e.year)


def active(events: Sequence[Event], year_value: float,
           hold_years: float) -> Optional[tuple]:
    """The marker to show, with its 0..1 fade, or None.

    `year_value` is fractional so the marker appears the instant the race
    crosses the year rather than snapping with the year counter.
    """
    best = None
    for e in events:
        age = year_value - e.year
        if 0.0 <= age <= hold_years:
            if best is None or age < best[1]:
                best = (e, age)
    if best is None:
        return None
    event, age = best
    ramp = hold_years * 0.18
    if age < ramp:
        alpha = age / ramp
    elif age > hold_years - ramp:
        alpha = max(0.0, (hold_years - age) / ramp)
    else:
        alpha = 1.0
    return event, alpha
