"""Narration script, generated from the data and the render timing.

Every line is tied to something that actually happens in the series -- a lead
change, a country entering the board, a marked event -- and carries the
timestamp it happens at in the finished video, so a voice track can be cut
against it without guessing.

Nothing here asserts why anything happened. The data shows a line moving and
a year with a name on it; a narrator claiming the one caused the other would
be inventing a finding the source cannot support.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Sequence, Tuple

from . import events as ev
from .data import Series, compact, ko_name, particle, ranking


#: when two lines land together the more important one survives
LEAD, EVENT, FRAME, ENTRY = 3, 2, 2, 1


@dataclass
class Line:
    at: float            # seconds into the finished video
    text: str
    weight: int = 1

    @property
    def stamp(self) -> str:
        return f"{int(self.at) // 60:01d}:{int(self.at) % 60:02d}"


def _timing(series: Series, yps: float, fps: int, intro: float, outro: float):
    span = len(series.years) - 1
    race = span / yps
    return intro, race, intro + race + outro


def _at(series: Series, year: int, intro: float, race: float) -> float:
    span = max(1, len(series.years) - 1)
    idx = max(0, min(span, year - series.years[0]))
    return intro + race * idx / span


def _lead_changes(series: Series) -> List[Tuple[int, str, str]]:
    out, prev = [], None
    for i, year in enumerate(series.years):
        leader = ranking(series.at(i), 1)[0][0]
        if prev is not None and leader != prev:
            out.append((year, leader, prev))
        prev = leader
    return out


def _entries(series: Series, rows: int) -> List[Tuple[int, str]]:
    """Countries arriving on the board and staying for a while."""
    out, seen = [], set(c for c, _ in ranking(series.at(0), rows))
    for i, year in enumerate(series.years[1:], start=1):
        board = {c for c, _ in ranking(series.at(i), rows)}
        for code in board - seen:
            later = all(code in {c for c, _ in ranking(series.at(j), rows)}
                        for j in range(i, min(i + 6, len(series.years))))
            if later:
                out.append((year, code))
        seen = board
    return out


def _name(series: Series, code: str, lang: str) -> str:
    """Read aloud, "Korea, Rep." and "Iran, Islamic Rep." are wrong; the
    statistical suffix is for a table, not a sentence."""
    english = series.names.get(code, code).split(",")[0].strip()
    return ko_name(code, english) if lang == "ko" else english


def generate(series: Series, *, rows: int = 12, yps: float = 1.0, fps: int = 30,
             intro: float = 1.6, outro: float = 2.6, lang: str = "en",
             dataset: str = "", limit: int = 12) -> List[Line]:
    intro_s, race_s, total = _timing(series, yps, fps, intro, outro)
    y0, y1 = series.years[0], series.years[-1]
    first = ranking(series.at(0), 1)[0]
    final = ranking(series.at(len(series.years) - 1), 3)
    marks = {e.year: e for e in ev.load(dataset)} if dataset else {}

    lines: List[Line] = []

    def add(at: float, text: str, weight: int = ENTRY) -> None:
        lines.append(Line(max(0.0, min(total - 0.4, at)), text, weight))

    lead = _name(series, first[0], lang)
    if lang == "ko":
        add(0.0, f"{y0}년부터 {y1}년까지, 나라별 순위가 어떻게 바뀌는지 봅니다.",
            FRAME)
        add(intro_s * 0.9,
            f"출발은 {lead}, {compact(first[1])}.", FRAME)
    else:
        add(0.0, f"From {y0} to {y1}, watch the ranking change.", FRAME)
        add(intro_s * 0.9, f"It starts with {lead}, at {compact(first[1])}.",
            FRAME)

    for year, code in _entries(series, rows)[:4]:
        who = _name(series, code, lang)
        at = _at(series, year, intro_s, race_s)
        if lang == "ko":
            add(at, f"{year}년, {who}{particle(who, '이', '가')} 순위권에 들어옵니다.",
                ENTRY)
        else:
            add(at, f"{year}: {who} arrives on the board.", ENTRY)

    # On indicators where the lead churns -- internet adoption swaps first
    # place a dozen times -- every change reads the same, so keep the ones
    # that frame the story: the first, the last, and a spread between.
    changes = _lead_changes(series)
    if len(changes) > 4:
        middle = changes[1:-1]
        step = max(1, len(middle) // 2)
        changes = [changes[0]] + middle[::step][:2] + [changes[-1]]
    for year, winner, loser in changes:
        w, l = _name(series, winner, lang), _name(series, loser, lang)
        at = _at(series, year, intro_s, race_s)
        if lang == "ko":
            add(at,
                f"{year}년, {w}{particle(w, '이', '가')} "
                f"{l}{particle(l, '을', '를')} 제치고 1위에 오릅니다.", LEAD)
        else:
            add(at, f"{year}: {w} passes {l} and takes first place.", LEAD)

    for year, event in sorted(marks.items()):
        if not (y0 <= year <= y1):
            continue
        at = _at(series, year, intro_s, race_s)
        who = [c for c in event.countries if c in series.names]
        if lang == "ko":
            where = ("전 세계" if not who
                     else ", ".join(_name(series, c, lang) for c in who))
            add(at, f"{year}년, {event.name('ko')}. {where}.", EVENT)
        else:
            where = ("Worldwide." if not who
                     else ", ".join(_name(series, c, lang) for c in who) + ".")
            add(at, f"{year}: {event.name('en')}. {where}", EVENT)

    tail = ", ".join(_name(series, c, lang) for c, _ in final)
    end = intro_s + race_s + 0.4
    if lang == "ko":
        add(end, f"{y1}년 최종 순위는 {tail} 순입니다.", FRAME)
    else:
        add(end, f"By {y1} the order is {tail}.", FRAME)

    # Thin out lines that would land on top of each other, keeping the more
    # important one. Keeping whichever came first dropped "India passes
    # China" because a worldwide marker happened to land a moment earlier --
    # the one line the episode exists for.
    lines.sort(key=lambda ln: (ln.at, -ln.weight))
    spaced: List[Line] = []
    for line in lines:
        if spaced and line.at - spaced[-1].at < 2.2:
            if line.weight > spaced[-1].weight:
                spaced[-1] = line
            continue
        spaced.append(line)
    if len(spaced) > limit:
        keep = sorted(sorted(spaced, key=lambda ln: -ln.weight)[:limit],
                      key=lambda ln: ln.at)
        spaced = keep
    return spaced


def render_text(series: Series, lines: Sequence[Line], lang: str = "en") -> str:
    head = "내레이션 대본" if lang == "ko" else "NARRATION SCRIPT"
    note = ("각 줄 앞의 시각은 완성 영상 기준입니다. 그 시점에 맞춰 음성을 "
            "얹으면 됩니다." if lang == "ko" else
            "Timestamps are positions in the finished video; place each line "
            "at its mark.")
    out = [f"[{lang}] {head}", "-" * 46, note, ""]
    out += [f"{ln.stamp}  {ln.text}" for ln in lines]
    out += ["", "── 음성 합성용 (시각 제거) ──" if lang == "ko"
            else "-- plain text for the voice tool --", ""]
    out += [ln.text for ln in lines]
    return "\n".join(out)
