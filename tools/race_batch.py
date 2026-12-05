"""Render every race episode: video, thumbnail and bilingual upload copy.

Each episode is a different indicator, so the batch cannot drift into one
template with swapped inputs -- the thing that gets channels demonetised.
"""

from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
import sys  # noqa: E402

sys.path.insert(0, str(ROOT))

from barrace import build as rbuild  # noqa: E402
from barrace.data import DATA, load  # noqa: E402
from barrace.publish import copy_for, thumbnail  # noqa: E402
from barrace.script import generate as gen_script, render_text  # noqa: E402

PLAN = ROOT / "plans" / "races.json"
PRIMER = ("Each bar is a country · longer = higher"
          "|The year is in the top right")


def render_one(job: dict) -> dict:
    ep, outdir = job["episode"], Path(job["outdir"])
    eid = ep["id"]
    started = time.time()
    try:
        outdir.mkdir(parents=True, exist_ok=True)
        mp4 = outdir / f"{eid}.mp4"
        data_path = str(DATA / ep["data"])
        rbuild.build(rbuild.options(
            preset=job.get("preset", "wide"),
            data=data_path,
            rows=ep.get("rows", 12),
            years_per_second=ep.get("yps", 0.3) * job.get("speed", 1.0),
            title=ep.get("title", ""),
            hook=ep.get("hook", ""),
            primer=PRIMER,
            highlight=ep.get("highlight", ""),
            narrate=job.get("narrate", False),
            out=str(mp4),
        ))
        series = load(data_path)
        thumbnail(series, ep.get("headline") or ep["title"],
                  kicker=f"{series.years[0]}-{series.years[-1]}  |  "
                         f"World Bank Open Data").save(outdir / f"{eid}.png")
        yps = ep.get("yps", 0.3) * job.get("speed", 1.0)
        for lang in ("en", "ko"):
            suffix = "script.txt" if lang == "en" else "script.ko.txt"
            lines = gen_script(series, rows=ep.get("rows", 12), yps=yps,
                               dataset=ep["data"], lang=lang)
            (outdir / f"{eid}.{suffix}").write_text(
                render_text(series, lines, lang) + "\n", encoding="utf-8")
        for lang in ("en", "ko"):
            name = f"{eid}.txt" if lang == "en" else f"{eid}.ko.txt"
            (outdir / name).write_text(
                f"EPISODE {eid}\nHOOK ON SCREEN: {ep.get('hook', '')}\n\n"
                f"{copy_for(series, lang, ep.get('rows', 12))}\n",
                encoding="utf-8")
        return {"id": eid, "ok": True, "seconds": time.time() - started}
    except Exception as exc:
        return {"id": eid, "ok": False, "seconds": time.time() - started,
                "error": f"{type(exc).__name__}: {exc}",
                "trace": traceback.format_exc()}


def main(argv=None):
    p = argparse.ArgumentParser(prog="tools.race_batch")
    p.add_argument("--plan", default=str(PLAN))
    p.add_argument("--ids", default="")
    p.add_argument("--outdir", default="out/races")
    p.add_argument("--preset", default="wide")
    p.add_argument("--narrate", action="store_true",
                   help="speak each episode's generated script over the race")
    p.add_argument("--speed", type=float, default=1.0,
                   help="multiplier on each episode's years-per-second; 3.3 "
                        "turns the 3.5-minute cuts into roughly a minute")
    p.add_argument("--workers", type=int, default=3)
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args(argv)

    plan = json.loads(Path(a.plan).read_text(encoding="utf-8"))
    eps = plan["episodes"]
    if a.ids:
        want = {i.strip() for i in a.ids.split(",") if i.strip()}
        eps = [e for e in eps if e["id"] in want]
    if not eps:
        raise SystemExit("nothing selected")

    for e in eps:
        src = load(str(DATA / e["data"]))
        span = len(src.years) - 1
        print(f"  {e['id']}  {e['data']:24s} {src.years[0]}-{src.years[-1]}  "
              f"~{span / e.get('yps', 0.3):.0f}s  {e['title']}")
    if a.dry_run:
        return 0

    jobs = [{"episode": e, "outdir": str(Path(a.outdir) / e["id"]),
             "preset": a.preset, "speed": a.speed,
             "narrate": a.narrate} for e in eps]
    started = time.time()
    print(f"\nrendering {len(jobs)} episode(s) with {a.workers} worker(s)...\n",
          flush=True)
    with mp.get_context("spawn").Pool(a.workers) as pool:
        results = pool.map(render_one, jobs)

    bad = [r for r in results if not r["ok"]]
    for r in sorted(results, key=lambda r: r["id"]):
        print(f"  {'ok  ' if r['ok'] else 'FAIL'} {r['id']}  {r['seconds']:6.1f}s"
              + ("" if r["ok"] else f"  {r['error']}"))
    print(f"\n{len(results) - len(bad)}/{len(results)} in "
          f"{time.time() - started:.0f}s -> {a.outdir}/")
    for r in bad:
        print(f"\n--- {r['id']} ---\n{r['trace']}")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
