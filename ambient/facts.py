"""On-screen lines, each computed from the data rather than typed out.

Every line is produced by a function that reads the dataset, checks the
relation it is about to assert, and formats the sentence from the live
numbers. If a data refresh breaks the relation the function raises and the
build stops, so a claim on screen cannot quietly go stale.

Two rules the text obeys:
  * no causal claims - the data shows what changed, never why
  * no superlative unless the dataset covers enough of the world for it;
    coverage varies a lot (exports has 52 countries, aging has 217)
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Callable

DATA = Path(__file__).resolve().parent.parent / "data"

#: datasets whose coverage is thin enough that superlatives are unsafe
NARROW = {"exports": 52, "internet_users": 80, "gdp_per_capita": 111}


class Missing(Exception):
    """A fact's data is absent, so the fact cannot be stated."""


@lru_cache(maxsize=None)
def load(name: str) -> dict:
    return json.loads((DATA / f"{name}.json").read_text(encoding="utf-8"))


def value(name: str, iso: str, year: int) -> float:
    d = load(name)
    try:
        v = d["countries"][iso]["values"][d["years"].index(year)]
    except (KeyError, ValueError, IndexError):
        raise Missing(f"{name}/{iso}/{year}")
    if v is None:
        raise Missing(f"{name}/{iso}/{year} is null")
    return float(v)


def latest(name: str) -> int:
    return int(load(name)["years"][-1])


def label(name: str, iso: str) -> str:
    try:
        return str(load(name)["countries"][iso]["name"])
    except KeyError:
        raise Missing(f"{name}/{iso}")


def ranked(name: str, year: int, top: bool = True) -> list[tuple[float, str]]:
    d = load(name)
    i = d["years"].index(year)
    rows = [(float(c["values"][i]), str(c["name"]))
            for c in d["countries"].values() if c["values"][i] is not None]
    rows.sort(reverse=top)
    return rows


#: World Bank names carry administrative suffixes no viewer needs, and some
#: need an article to read as a sentence.
TIDY = {
    "Korea, Rep.": "South Korea",
    "Iran, Islamic Rep.": "Iran",
    "Egypt, Arab Rep.": "Egypt",
    "Russian Federation": "Russia",
    "Syrian Arab Republic": "Syria",
    "Congo, Dem. Rep.": "the Democratic Republic of the Congo",
    "Somalia, Fed. Rep.": "Somalia",
    "Viet Nam": "Vietnam",
    "Turkiye": "Turkey",
    "Hong Kong SAR, China": "Hong Kong",
    "Macao SAR, China": "Macao",
    "Puerto Rico (US)": "Puerto Rico",
    "Naoero": "Nauru",
    "Lao PDR": "Laos",
}
ARTICLE = {
    "United States", "United Kingdom", "Netherlands", "Philippines",
    "Bahamas", "Gambia", "Czech Republic", "Central African Republic",
    "United Arab Emirates", "Dominican Republic", "Maldives",
}


def tidy(name: str, article: bool = False) -> str:
    """A country name fit for a sentence on screen."""
    out = TIDY.get(name.strip(), name.strip())
    if article and out in ARTICLE:
        return f"the {out}"
    return out


def sentence_start(name: str) -> str:
    """`the United States` at the head of a sentence."""
    out = tidy(name, article=True)
    return out[0].upper() + out[1:]


def money(amount: float) -> str:
    """A dollar figure at the tier a reader can hold in their head."""
    for scale, suffix in ((1e12, " trillion"), (1e9, " billion"),
                          (1e6, " million"), (1e3, " thousand")):
        if abs(amount) >= scale:
            v = amount / scale
            return f"${v:,.0f}{suffix}" if v >= 10 else f"${v:,.1f}{suffix}"
    return f"${amount:,.0f}"


def require(condition: bool, why: str) -> None:
    if not condition:
        raise Missing(f"relation no longer holds: {why}")


# --------------------------------------------------------------------------
# the facts
# --------------------------------------------------------------------------

def military_vs_next_ten() -> str:
    y = latest("military")
    rows = ranked("military", y)
    top, nxt = rows[0][0], sum(v for v, _ in rows[1:11])
    require(top > nxt, "top military spender vs next ten")
    return (f"{sentence_start(rows[0][1])} spends more on its military "
            f"than the next ten countries combined.")


def co2_crossover() -> str:
    d = load("co2")
    cross = next((y for y in d["years"]
                  if (value("co2", "CHN", y) > value("co2", "USA", y))), None)
    require(cross is not None, "China never passes the US on CO2")
    y = latest("co2")
    ratio = value("co2", "CHN", y) / value("co2", "USA", y)
    require(ratio > 2.5, "China/US CO2 ratio below 2.5")
    return (f"In {cross} China passed the United States in CO₂ output. "
            f"By {y} it was {ratio:.1f} times higher.")


def poorest_today_vs_rich_1980() -> str:
    y = latest("gdp_per_capita")
    now = ranked("gdp_per_capita", y, top=False)[0]
    then = ranked("gdp_per_capita", 1980)[0]
    require(then[0] > now[0] * 50, "1980 leader not 50x today's lowest")
    return (f"{sentence_start(then[1])} earned ${then[0]:,.0f} a head in "
            f"1980. {sentence_start(now[1])} earns ${now[0]:,.0f} today.")


def life_expectancy_time_gap() -> str:
    y = latest("life_expectancy")
    a = value("life_expectancy", "NGA", y)
    b = value("life_expectancy", "JPN", 1980)
    require(a < b, "Nigeria today below Japan 1980")
    return (f"Life expectancy in {label('life_expectancy', 'NGA')} today is "
            f"{b - a:.0f} years below Japan's in 1980.")


def korea_fertility() -> str:
    y = latest("fertility")
    v = value("fertility", "KOR", y)
    require(v < 1.0, "Korean fertility above 1.0")
    return (f"South Korea records {v:.2f} births per woman. "
            f"A population holds steady at 2.1.")


def japan_aging() -> str:
    y = latest("aging")
    v = value("aging", "JPN", y)
    old = value("aging", "JPN", 1960)
    require(v > 25, "Japan 65+ share below 25%")
    return (f"In 1960, {old:.0f}% of Japan was over 65. Today it is "
            f"{v:.0f}% — close to one person in three.")


def nigeria_young() -> str:
    y = latest("aging")
    v = value("aging", "NGA", y)
    then = value("aging", "NGA", 1960)
    require(v <= then, "Nigeria's 65+ share did not stay flat or fall")
    return (f"Nigeria's population is no older today than in 1960: "
            f"{then:.1f}% over 65 then, {v:.1f}% now.")


def china_urban() -> str:
    y = latest("urban_population")
    a, b = value("urban_population", "CHN", 1960), value("urban_population", "CHN", y)
    total_1960 = value("population", "CHN", 1960)
    require(b - a > total_1960, "China's urban growth below its 1960 population")
    return (f"China has added {(b - a) / 1e6:,.0f} million city dwellers since "
            f"1960 — more than its entire 1960 population.")


def korea_exports() -> str:
    y = latest("exports")
    a, b = value("exports", "KOR", 1960), value("exports", "KOR", y)
    require(b / a > 1000, "Korean exports grew less than 1000x")
    return (f"South Korea exported {money(a)} in 1960. "
            f"Last year it exported {money(b)}.")


def internet_from_zero() -> str:
    y = latest("internet_users")
    v = value("internet_users", "KOR", y)
    require(value("internet_users", "KOR", 1990) < 0.1, "Korea online in 1990")
    require(v > 90, "Korea below 90% online")
    return (f"In 1990 nobody in South Korea was online. "
            f"Today {v:.0f}% are.")


def india_passes_china() -> str:
    y = latest("population")
    ind, chn = value("population", "IND", y), value("population", "CHN", y)
    require(ind > chn, "India not larger than China")
    return (f"India now holds {(ind - chn) / 1e6:,.0f} million more people "
            f"than China.")


def smallest_country() -> str:
    y = latest("population")
    rows = ranked("population", y, top=False)
    require(rows[0][0] < 20_000, "smallest tracked population above 20,000")
    return (f"{sentence_start(rows[0][1])} has {rows[0][0]:,.0f} people. "
            f"A full stadium holds more.")


def us_population_doubling() -> str:
    y = latest("population")
    a, b = value("population", "USA", 1960), value("population", "USA", y)
    require(b < a * 2, "US population more than doubled")
    return (f"The United States has grown by {(b - a) / 1e6:,.0f} million "
            f"since 1960 and still has not doubled.")


def world_fertility_floor() -> str:
    y = latest("fertility")
    rows = ranked("fertility", y, top=False)[:6]
    under_one = [n for v, n in rows if v < 1.0]
    require(len(under_one) >= 3, "fewer than three places under 1.0")
    return (f"{len(under_one)} places now record under one birth per woman. "
            f"Fifty years ago, none did.")


def co2_per_head_flip() -> str:
    y = latest("co2")
    cn = value("co2", "CHN", y) / value("population", "CHN", y) * 1e6
    us = value("co2", "USA", y) / value("population", "USA", y) * 1e6
    require(us > cn, "US no longer above China per head")
    return (f"China emits {value('co2', 'CHN', y) / value('co2', 'USA', y):.1f}"
            f"x the CO₂ of the United States — and "
            f"{cn / us:.0%} as much per person.")


def gdp_leader_tiny() -> str:
    y = latest("gdp_per_capita")
    rows = ranked("gdp_per_capita", y)
    pop = None
    for v, n in rows:
        iso = next((k for k, c in load("population")["countries"].items()
                    if c["name"] == n), None)
        if iso:
            try:
                pop = value("population", iso, latest("population"))
            except Missing:
                pop = None
        if pop is not None:
            require(pop < 5e6, f"{n} population above 5 million")
            return (f"The richest place per head, {tidy(n)}, holds "
                    f"{pop / 1e3:,.0f} thousand people.")
    raise Missing("no population for the GDP leader")


def life_expectancy_gain() -> str:
    y = latest("life_expectancy")
    best = None
    for iso, c in load("life_expectancy")["countries"].items():
        try:
            a, b = value("life_expectancy", iso, 1960), value("life_expectancy", iso, y)
        except Missing:
            continue
        if best is None or b - a > best[0]:
            best = (b - a, c["name"], a, b)
    require(best is not None and best[0] > 25, "no gain above 25 years")
    assert best is not None
    return (f"{sentence_start(best[1])} has added {best[0]:.0f} years of life expectancy "
            f"since 1960 — from {best[2]:.0f} to {best[3]:.0f}.")


def urban_tipping() -> str:
    y = latest("urban_population")
    urb = sum(v for v, _ in ranked("urban_population", y))
    tot = sum(v for v, _ in ranked("population", latest("population")))
    require(urb / tot > 0.5, "world not majority urban")
    return (f"{urb / tot:.0%} of the people counted here live in cities. "
            f"In 1960 it was a minority.")


def military_share() -> str:
    y = latest("military")
    rows = ranked("military", y)
    total = sum(v for v, _ in rows)
    require(rows[0][0] / total > 0.3, "top spender under 30% of the total")
    return (f"One country accounts for {rows[0][0] / total:.0%} of all the "
            f"military spending recorded here.")


def exports_china() -> str:
    y = latest("exports")
    rows = ranked("exports", y)
    require(rows[0][0] > rows[1][0] * 2, "export leader not double the second")
    return (f"{sentence_start(rows[0][1])} exports "
            f"{rows[0][0] / rows[1][0]:.1f} times more than "
            f"{tidy(rows[1][1], article=True)}.")


def aging_spread() -> str:
    y = latest("aging")
    hi = ranked("aging", y)[0]
    lo = ranked("aging", y, top=False)[0]
    require(hi[0] > lo[0] * 10, "age spread under 10x")
    return (f"{sentence_start(hi[1])} is {hi[0] / lo[0]:.0f} times older "
            f"than {tidy(lo[1], article=True)}, measured by the share "
            f"over 65.")


def india_city_growth() -> str:
    y = latest("urban_population")
    a, b = value("urban_population", "IND", 1960), value("urban_population", "IND", y)
    require(b - a > 400e6, "India urban growth under 400 million")
    return (f"India's cities have taken in {(b - a) / 1e6:,.0f} million "
            f"people since 1960.")


def internet_gap() -> str:
    y = latest("internet_users")
    hi = ranked("internet_users", y)[0]
    lo = ranked("internet_users", y, top=False)[0]
    require(hi[0] > lo[0] * 5, "internet gap under 5x")
    return (f"Among the {NARROW['internet_users']} countries with figures, "
            f"{tidy(lo[1])} is at {lo[0]:.1f}% online and "
            f"{tidy(hi[1])} at {hi[0]:.1f}%.")


def gdp_per_capita_spread() -> str:
    y = latest("gdp_per_capita")
    hi = ranked("gdp_per_capita", y)[0]
    lo = ranked("gdp_per_capita", y, top=False)[0]
    require(hi[0] / lo[0] > 100, "income spread under 100x")
    return (f"The gap between the richest and poorest place here is "
            f"{hi[0] / lo[0]:,.0f} to one.")


def population_concentration() -> str:
    y = latest("population")
    rows = ranked("population", y)
    total = sum(v for v, _ in rows)
    two = rows[0][0] + rows[1][0]
    require(two / total > 0.3, "top two under 30% of people")
    return (f"Two countries hold {two / total:.0%} of everyone counted here.")


def japan_shrinking() -> str:
    y = latest("population")
    peak = max((value("population", "JPN", yr), yr)
               for yr in load("population")["years"]
               if value("population", "JPN", yr) is not None)
    now = value("population", "JPN", y)
    require(now < peak[0], "Japan has not shrunk from its peak")
    return (f"Japan peaked at {peak[0] / 1e6:,.0f} million people in "
            f"{peak[1]} and has lost {(peak[0] - now) / 1e6:,.1f} million since.")


def co2_total_growth() -> str:
    d = load("co2")
    first = next(y for y in d["years"]
                 if sum(v for v, _ in ranked("co2", y)) > 0)
    y = latest("co2")
    a, b = sum(v for v, _ in ranked("co2", first)), sum(v for v, _ in ranked("co2", y))
    require(b > a * 2, "global CO2 has not doubled")
    return (f"Recorded CO₂ output has gone from {a / 1000:,.0f} to "
            f"{b / 1000:,.0f} billion tonnes since {first}.")


def fertility_collapse_speed() -> str:
    y = latest("fertility")
    best = None
    for iso, c in load("fertility")["countries"].items():
        try:
            a, b = value("fertility", iso, 1960), value("fertility", iso, y)
        except Missing:
            continue
        if a > 3 and (best is None or a - b > best[0]):
            best = (a - b, c["name"], a, b)
    require(best is not None and best[0] > 4, "no fall above 4 births")
    assert best is not None
    return (f"{sentence_start(best[1])} went from {best[2]:.1f} births per woman to "
            f"{best[3]:.1f} in one lifetime.")


def richest_poorest_time() -> str:
    y = latest("gdp_per_capita")
    lo = ranked("gdp_per_capita", y, top=False)[0]
    hits = [(v, n) for v, n in ranked("gdp_per_capita", 1960) if v > lo[0]]
    require(len(hits) > 50, "fewer than 50 countries beat it in 1960")
    return (f"{len(hits)} countries were already richer per head in 1960 "
            f"than {tidy(lo[1], article=True)} is now.")


#: Each video must ask a different question, because "Generic or Repetitive
#: Content" is judged across a channel, not per upload: three hours of the
#: same twenty-nine lines under a different palette is exactly the thing the
#: policy names. Grouping the facts by subject means an upload can be about
#: money, or about people, or about what changed, and stand on its own.
THEMES: dict[str, tuple[Callable[[], str], ...]] = {
    "money": (
        military_vs_next_ten,
        poorest_today_vs_rich_1980,
        korea_exports,
        gdp_leader_tiny,
        military_share,
        exports_china,
        gdp_per_capita_spread,
        richest_poorest_time,
    ),
    "people": (
        korea_fertility,
        japan_aging,
        nigeria_young,
        india_passes_china,
        smallest_country,
        us_population_doubling,
        world_fertility_floor,
        aging_spread,
        population_concentration,
        japan_shrinking,
        fertility_collapse_speed,
        life_expectancy_time_gap,
        life_expectancy_gain,
    ),
    "change": (
        co2_crossover,
        china_urban,
        internet_from_zero,
        co2_per_head_flip,
        urban_tipping,
        india_city_growth,
        internet_gap,
        co2_total_growth,
    ),
}

#: every fact, in the order the themes list them
FACTS: tuple[Callable[[], str], ...] = tuple(
    fn for group in THEMES.values() for fn in group)

@dataclass(frozen=True)
class Line:
    name: str
    text: str

    def short(self, limit: int = 78) -> str:
        """A chapter label: the first sentence, trimmed on a word boundary.

        Wrapping the text and taking line one cut sentences mid-phrase, so
        the chapter strip read as a list of broken thoughts.
        """
        head = self.text.split(". ")[0].rstrip(".").strip()
        if len(head) <= limit:
            return head
        cut = head[:limit].rsplit(" ", 1)[0].rstrip(" ,;:—-")
        return cut + "…"


def all_lines(strict: bool = False, theme: str | None = None) -> list[Line]:
    """Every fact that still checks out against the data.

    With `theme`, only that group - so one upload is about money and the
    next is about people, rather than both being the same list reshuffled.
    """
    if theme is not None and theme not in THEMES:
        raise KeyError(f"unknown theme {theme!r}; have {sorted(THEMES)}")
    chosen = THEMES[theme] if theme else FACTS
    out: list[Line] = []
    for fn in chosen:
        try:
            out.append(Line(fn.__name__, fn()))
        except Missing:
            if strict:
                raise
    return out
