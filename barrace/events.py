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
import re
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Sequence

PLAN = Path(__file__).resolve().parent.parent / "plans" / "events.json"


PHOTOS = Path(__file__).resolve().parent.parent / "data" / "photos"
MANIFEST = PHOTOS / "manifest.json"


@dataclass(frozen=True)
class Event:
    year: int
    label: str
    scope: Sequence[str]
    #: ISO3 codes this happened to; empty means worldwide
    countries: Sequence[str] = ()
    label_ko: str = ""

    def name(self, lang: str = "en") -> str:
        return self.label_ko if (lang == "ko" and self.label_ko) else self.label

    @property
    def worldwide(self) -> bool:
        return not self.countries


def credit_line(entry: dict) -> str:
    """What has to appear on screen for this image.

    Public domain and CC0 need nothing, but naming the source is cheap and
    honest. CC-BY needs the author, so the card burns it into the frame: that
    travels with the video, which a link in a description does not.
    """
    licence = (entry.get("licence") or "").strip()
    artist = re.sub(r"<[^>]+>", "", entry.get("artist") or "")
    artist = re.sub(r"\s+", " ", artist).strip()
    parts = []
    if artist and "cc by" in licence.lower():
        parts.append(artist[:48])
    if licence:
        parts.append(licence[:28])
    parts.append("Wikimedia Commons")
    return "  \u00b7  ".join(parts)


def photos() -> dict:
    """year -> {path, licence, credit} for the images cleared for use.

    Only entries marked `use` after review are returned. The licence filter
    at download time keeps the set legal; this keeps it relevant, which is a
    separate question -- a public-domain photo of the wrong decade is worse
    than no photo.
    """
    if not MANIFEST.exists():
        return {}
    raw = json.loads(MANIFEST.read_text(encoding="utf-8"))
    out = {}
    for year, entry in raw.items():
        if not entry.get("use"):
            continue
        path = PHOTOS / entry.get("file", "")
        if path.exists():
            out[int(year)] = {
                "path": str(path),
                "licence": entry.get("licence", ""),
                "title": entry.get("title", ""),
                "source": entry.get("descriptionurl", ""),
                "artist": entry.get("artist", ""),
                "credit": credit_line(entry),
            }
    return out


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
            out.append(Event(int(e["year"]), e["label"], tuple(scope),
                             tuple(e.get("countries") or ()),
                             e.get("label_ko", "")))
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
