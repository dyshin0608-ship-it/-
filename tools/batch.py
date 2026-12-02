"""Render episodes from the plan: video, upload copy and thumbnail together.

Refuses to run if the plan does not lint. That gate is the point: the easiest
way for a generated channel to get demonetised is to let the plan quietly decay
into one template, and the moment you can batch-render thirty videos is exactly
the moment that becomes tempting.

    python3 -m tools.batch --ids a1,b1 --workers 2
    python3 -m tools.batch --axis sound --dry-run
    python3 -m tools.batch --all
"""

from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import sys
import time
import traceback
from pathlib import Path
from typing import Dict, List

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools import lint_plan, metadata, thumbnail  # noqa: E402
from visrace import build as vbuild  # noqa: E402

PLAN = ROOT / "plans" / "episodes.json"
#: anything longer is a deliberate overnight job, not part of a batch
LONG_SECONDS = 300


def render_one(job: Dict) -> Dict:
    ep, outdir, seed = job["episode"], Path(job["outdir"]), job["seed"]
    eid = ep["id"]
    rd = dict(ep["render"])
    started = time.time()
    try:
        outdir.mkdir(parents=True, exist_ok=True)
        mp4 = outdir / f"{eid}.mp4"

        args = vbuild.options(
            preset=rd["preset"],
            mode=rd.get("mode", "race"),
            algos=",".join(rd["algos"]),
            items=rd.get("items", 0),
            seconds=rd.get("seconds", 0.0),
            shape=rd.get("shape", "shuffle"),
            blind=bool(rd.get("blind", False)),
            title=rd.get("title", ""),
            hook=ep["question"],
            outro=rd.get("outro", 2.4),
            seed=seed,
            out=str(mp4),
        )
        vbuild.build(args)

        # one video, one upload text per language: with no narration a second
        # language costs only the copy around the video
        for lang in metadata.LANGS:
            suffix = "txt" if lang == "en" else f"{lang}.txt"
            (outdir / f"{eid}.{suffix}").write_text(
                f"EPISODE {eid}  [{ep['axis']}]\n"
                f"PLANNED TITLE: {ep['title']}\n"
                f"HOOK ON SCREEN: {ep['question']}\n\n"
                f"{_meta_args(rd, lang)}\n", encoding="utf-8")

        thumb = thumbnail.build(
            rd.get("title") or ep["title"],
            rd["algos"],
            rd.get("items", 48),
            seed,
            rd.get("shape", "shuffle"),
            kicker=f"{rd.get('items', 48)} items  |  no narration  |  sound = data",
        )
        thumb.save(outdir / f"{eid}.png")
        return {"id": eid, "ok": True, "seconds": time.time() - started,
                "path": str(mp4)}
    except Exception as exc:                      # one bad episode must not
        return {"id": eid, "ok": False,           # abandon the rest of a batch
                "seconds": time.time() - started,
                "error": f"{type(exc).__name__}: {exc}",
                "trace": traceback.format_exc()}


def _meta_args(rd: Dict, lang: str = "en"):
    ns = argparse.Namespace()
    ns.algos = ",".join(rd["algos"])
    ns.mode = rd.get("mode", "race")
    ns.items = rd.get("items", 48)
    ns.shape = rd.get("shape", "shuffle")
    ns.lang = lang
    ns.json = False
    return metadata.build(ns)


def select(plan: Dict, args) -> List[Dict]:
    eps = {e["id"]: e for e in plan["episodes"]}
    order = plan.get("upload_order") or list(eps)
    chosen = [eps[i] for i in order if i in eps]
    if args.ids:
        want = [i.strip() for i in args.ids.split(",") if i.strip()]
        missing = [i for i in want if i not in eps]
        if missing:
            raise SystemExit(f"unknown episode id(s): {missing}")
        chosen = [eps[i] for i in want]
    if args.axis:
        chosen = [e for e in chosen if e["axis"] == args.axis]
    if args.format:
        chosen = [e for e in chosen if e["format"] == args.format]
    if not args.include_long:
        skipped = [e["id"] for e in chosen
                   if e["render"].get("seconds", 0) > LONG_SECONDS]
        if skipped:
            print(f"skipping long render(s) {skipped} "
                  f"(over {LONG_SECONDS}s; pass --include-long to force)")
        chosen = [e for e in chosen
                  if e["render"].get("seconds", 0) <= LONG_SECONDS]
    if args.limit:
        chosen = chosen[:args.limit]
    return chosen


def main(argv=None):
    p = argparse.ArgumentParser(prog="tools.batch")
    p.add_argument("--plan", default=str(PLAN))
    p.add_argument("--ids", default="", help="comma-separated episode ids")
    p.add_argument("--axis", default="")
    p.add_argument("--format", default="", choices=["", "short", "long", "ambient"])
    p.add_argument("--all", action="store_true")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--outdir", default="out/episodes")
    p.add_argument("--seed", type=int, default=20261202)
    p.add_argument("--workers", type=int, default=0)
    p.add_argument("--include-long", action="store_true")
    p.add_argument("--skip-existing", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--no-lint", action="store_true",
                   help="render without the plan gate (not recommended)")
    args = p.parse_args(argv)

    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))

    if not args.no_lint:
        report = lint_plan.lint(plan)
        if report.errors:
            for e in report.errors:
                print(f"ERROR  {e}")
            print("\nrefusing to render: the plan does not lint. "
                  "Fix the plan, or pass --no-lint if you know why.")
            return 1

    if not (args.ids or args.axis or args.format or args.all):
        p.error("choose what to render: --ids, --axis, --format or --all")

    chosen = select(plan, args)
    if args.skip_existing:
        before = len(chosen)
        chosen = [e for e in chosen
                  if not (Path(args.outdir) / e["id"] / f"{e['id']}.mp4").exists()]
        if before != len(chosen):
            print(f"skipping {before - len(chosen)} already rendered")
    if not chosen:
        print("nothing to render")
        return 0

    print(f"{len(chosen)} episode(s): " + ", ".join(e["id"] for e in chosen))
    for e in chosen:
        rd = e["render"]
        print(f"  {e['id']:4s} {e['format']:7s} {rd['preset']:10s} "
              f"{rd.get('mode', 'race'):6s} {rd.get('seconds', 0):5.0f}s  "
              f"{'/'.join(rd['algos'])}")
    if args.dry_run:
        return 0

    jobs = [{"episode": e, "outdir": str(Path(args.outdir) / e["id"]),
             "seed": args.seed} for e in chosen]
    workers = args.workers or max(1, min(len(jobs), (mp.cpu_count() or 2) // 2))
    started = time.time()
    print(f"\nrendering with {workers} worker(s)...")

    if workers == 1:
        results = [render_one(j) for j in jobs]
    else:
        with mp.get_context("spawn").Pool(workers) as pool:
            results = pool.map(render_one, jobs)

    ok = [r for r in results if r["ok"]]
    bad = [r for r in results if not r["ok"]]
    print()
    for r in sorted(results, key=lambda r: r["id"]):
        mark = "ok  " if r["ok"] else "FAIL"
        extra = "" if r["ok"] else f"  {r['error']}"
        print(f"  {mark} {r['id']:4s} {r['seconds']:6.1f}s{extra}")
    print(f"\n{len(ok)}/{len(results)} rendered in {time.time() - started:.0f}s "
          f"-> {args.outdir}/")
    for r in bad:
        print(f"\n--- {r['id']} traceback ---\n{r['trace']}")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
