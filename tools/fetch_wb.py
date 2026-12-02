"""Fetch a World Bank indicator into a dataset the race renderer can read.

Reproducible on purpose: the committed datasets can be regenerated and checked
against the source, which is the whole basis for claiming the picture is the
data. Aggregates ("World", income groups) are dropped by region id, because
leaving them in puts "World" permanently in first place.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
API = "https://api.worldbank.org/v2"


def _get(url: str, tries: int = 4):
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=90) as fh:
                return json.load(fh)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            if attempt == tries - 1:
                raise
            print(f"  retry {attempt + 1} after {exc}", file=sys.stderr)
            time.sleep(2 * (attempt + 1))


def real_countries() -> dict:
    """Country codes that are countries. Aggregates carry region id 'NA'."""
    payload = _get(f"{API}/country?format=json&per_page=400")
    return {c["id"]: c for c in payload[1] if c["region"]["id"] != "NA"}


def fetch(indicator: str, y0: int, y1: int) -> list:
    rows, page = [], 1
    while True:
        payload = _get(f"{API}/country/all/indicator/{indicator}"
                       f"?format=json&date={y0}:{y1}&per_page=20000&page={page}")
        meta, chunk = payload[0], payload[1] or []
        rows.extend(chunk)
        if page >= meta["pages"]:
            return rows
        page += 1
        time.sleep(0.3)


def build(indicator: str, name: str, y0: int, y1: int, min_countries: int = 60,
          scale: float = 1.0, unit: str = "") -> dict:
    countries = real_countries()
    rows = fetch(indicator, y0, y1)
    by_country: dict[str, dict[int, float]] = {}
    for r in rows:
        code = r["countryiso3code"]
        if code in countries and r["value"] is not None:
            by_country.setdefault(code, {})[int(r["date"])] = float(r["value"]) * scale

    all_years = sorted({y for v in by_country.values() for y in v})
    # keep only years where enough countries report, so the chart never opens
    # on a handful of bars and then jumps
    years = [y for y in all_years
             if sum(1 for v in by_country.values() if y in v) >= min_countries]
    if not years:
        raise SystemExit(f"{indicator}: no year has {min_countries}+ countries")
    years = list(range(years[0], years[-1] + 1))

    kept = {}
    for code, vals in by_country.items():
        have = [y for y in years if y in vals]
        if len(have) < len(years) * 0.9:        # tolerate a few gaps, not holes
            continue
        filled, last = [], None
        for y in years:
            if y in vals:
                last = vals[y]
            if last is None:
                break
            filled.append(last)                  # carry forward across a gap
        if len(filled) == len(years):
            kept[code] = filled

    if len(kept) < min_countries:
        raise SystemExit(f"{indicator}: only {len(kept)} countries with coverage")

    return {
        "indicator": indicator,
        "indicator_name": name,
        "unit": unit,
        "source": "World Bank Open Data (api.worldbank.org)",
        "fetched": time.strftime("%Y-%m-%d"),
        "years": years,
        "countries": {c: {"name": countries[c]["name"],
                          "region": countries[c]["region"]["value"],
                          # drives the flag; the chart is far easier to read
                          # with one beside each name
                          "iso2": (countries[c].get("iso2Code") or "").strip().upper(),
                          "values": kept[c]}
                      for c in sorted(kept)},
    }


def main(argv=None):
    p = argparse.ArgumentParser(prog="tools.fetch_wb")
    p.add_argument("indicator")
    p.add_argument("--name", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--from-year", type=int, default=1960)
    p.add_argument("--to-year", type=int, default=2024)
    p.add_argument("--min-countries", type=int, default=60)
    p.add_argument("--scale", type=float, default=1.0)
    p.add_argument("--unit", default="")
    a = p.parse_args(argv)

    ds = build(a.indicator, a.name, a.from_year, a.to_year, a.min_countries,
               a.scale, a.unit)
    out = DATA / a.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(ds, ensure_ascii=False), encoding="utf-8")
    top = sorted(ds["countries"].items(), key=lambda kv: -kv[1]["values"][-1])[:3]
    print(f"{a.out}: {len(ds['countries'])} countries, "
          f"{ds['years'][0]}-{ds['years'][-1]} | top: "
          + ", ".join(f"{c['name']} {c['values'][-1]:,.0f}" for _, c in top))


if __name__ == "__main__":
    main()
