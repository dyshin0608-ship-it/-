#!/usr/bin/env python3
"""
split_with_filler.py — 끝에 버리는 문장이 붙은 묶음 음성을 자른다.

Gemini TTS 는 묶음 끝에서 말을 끊는 일이 있다. 그래서 요청할 때 끝에 버리는
문장을 하나 붙여 두고, 자를 때 그 문장을 떼어낸다.

사용법:
    python tools/split_with_filler.py <음원> --from H01 --to M05 \
        --script narration/ep3_script.tsv --pronounce narration/pronounce_ep3.tsv \
        --outdir audio_ep3 --filler "여기까지입니다."
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

FILLER_ID = "ZZFILLER"


def main():
    ap = argparse.ArgumentParser(description="버리는 문장이 붙은 묶음 자르기")
    ap.add_argument("source", type=Path)
    ap.add_argument("--from", dest="frm", required=True)
    ap.add_argument("--to", dest="to", required=True)
    ap.add_argument("--script", required=True, type=Path)
    ap.add_argument("--pronounce", required=True, type=Path)
    ap.add_argument("--outdir", required=True, type=Path)
    ap.add_argument("--filler", required=True)
    ap.add_argument("--extra", nargs=argparse.REMAINDER, default=[])
    a = ap.parse_args()

    rows = [l.split("\t", 1) for l in
            a.script.read_text(encoding="utf-8").splitlines() if l.strip()]
    ids = [p for p, _ in rows]
    i0, i1 = ids.index(a.frm), ids.index(a.to)

    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        tmp_script = td / "script.tsv"
        tmp_script.write_text(
            "\n".join(f"{p}\t{t}" for p, t in rows[i0:i1 + 1])
            + f"\n{FILLER_ID}\t{a.filler}\n", encoding="utf-8")
        out = td / "cut"
        r = subprocess.run([sys.executable, "tools/split_narration.py", str(a.source),
                            "--from", a.frm, "--to", FILLER_ID, "--auto",
                            "--script", str(tmp_script),
                            "--pronounce", str(a.pronounce),
                            "--outdir", str(out), *a.extra])
        if r.returncode != 0:
            sys.exit(r.returncode)
        a.outdir.mkdir(parents=True, exist_ok=True)
        moved = 0
        for p in ids[i0:i1 + 1]:
            src = out / f"{p}.mp3"
            if src.is_file():
                shutil.move(str(src), a.outdir / f"{p}.mp3")
                moved += 1
        print(f"  버리는 문장 제외하고 {moved}개 저장 → {a.outdir}/")


if __name__ == "__main__":
    main()
