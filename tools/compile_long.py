"""Chain episodes into a long-form upload with chapters.

A single race runs three and a half minutes. Mid-roll ads need eight, and
watch hours -- the thing the Partner Program actually counts -- come from
length times retention, not from upload count. Three or four races in one
video clears the bar and gives a viewer somewhere to skip to.

Chapters are written as the timestamp list YouTube reads from a description;
the first must be 00:00 or it ignores the whole list.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

PLAN = ROOT / "plans" / "races.json"

#: theme -> episode ids, in play order
BUNDLES = {
    "money": ("r02", "r03", "r07"),
    "people": ("r01", "r04", "r08", "r09"),
    "change": ("r05", "r06", "r10"),
}
BUNDLE_TITLES = {
    "money": "Where the World's Money Went, 1960-2024",
    "people": "Everything That Happened to the World's Population",
    "change": "How the World Changed: Cities, the Internet, and Carbon",
}


def duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, check=True).stdout.strip()
    return float(out)


def stamp(seconds: float) -> str:
    total = int(seconds)
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def build(name: str, ids, srcdir: Path, outdir: Path, plan: dict) -> dict:
    titles = {e["id"]: e.get("title_en") or e["title"] for e in plan["episodes"]}
    parts = [srcdir / i / f"{i}.mp4" for i in ids]
    missing = [str(p) for p in parts if not p.exists()]
    if missing:
        raise SystemExit(f"{name}: missing {missing}")

    outdir.mkdir(parents=True, exist_ok=True)
    listing = outdir / f"{name}.ffconcat"
    listing.write_text("".join(f"file '{p.resolve()}'\n" for p in parts),
                       encoding="utf-8")
    target = outdir / f"{name}.mp4"
    # stream copy: every part came out of the same encoder with the same
    # settings, so re-encoding would only lose a generation
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat",
                    "-safe", "0", "-i", str(listing), "-c", "copy",
                    "-movflags", "+faststart", str(target)], check=True)
    listing.unlink()

    chapters, at = [], 0.0
    for i, part in zip(ids, parts):
        chapters.append(f"{stamp(at)} {titles[i]}")
        at += duration(part)
    total = duration(target)
    return {"name": name, "path": target, "total": total,
            "chapters": chapters, "ids": list(ids)}


def main(argv=None):
    p = argparse.ArgumentParser(prog="tools.compile_long")
    p.add_argument("--srcdir", default="out/long")
    p.add_argument("--outdir", default="out/bundles")
    a = p.parse_args(argv)

    plan = json.loads(PLAN.read_text(encoding="utf-8"))
    src, out = Path(a.srcdir), Path(a.outdir)
    for name, ids in BUNDLES.items():
        info = build(name, ids, src, out, plan)
        mins = info["total"] / 60
        flag = "mid-roll OK" if info["total"] >= 480 else "UNDER 8 MIN"
        print(f"{name:8s} {mins:5.1f} min  {flag}  -> {info['path']}")
        body = [BUNDLE_TITLES[name], "", "Chapters:"]
        body += [f"  {c}" for c in info["chapters"]]
        body += ["", "Every figure is World Bank Open Data, unaltered.",
                 "Nothing on screen or in the audio is stock or licensed: the "
                 "charts, the music and the narration are generated from the "
                 "data itself.", "",
                 "Narration uses a synthesised voice -- tick the GenAI "
                 "disclosure in Studio when uploading."]
        (out / f"{name}.txt").write_text("\n".join(body) + "\n", encoding="utf-8")
        for c in info["chapters"]:
            print(f"           {c}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
