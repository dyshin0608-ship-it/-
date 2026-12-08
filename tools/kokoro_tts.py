#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""오프라인 영어 TTS — Kokoro-82M ONNX. 줄마다 파일 하나씩 만든다.

Gemini TTS 와 달리 API 키도 하루 한도도 없다. 묶음으로 묶어 생성한 뒤
묵음으로 자르는 과정이 없으므로 줄 경계가 어긋나거나 묶음 끝이
잘리는 문제가 생기지 않는다.

모델 파일(약 350MB)은 저장소에 두지 않는다. 없으면 받는다.

    python3 tools/kokoro_tts.py \
      --script narration/ep9_script.tsv \
      --pronounce narration/pronounce_ep9.tsv \
      --voice am_onyx --outdir audio_ep9

한 줄만 다시 만들 때는 --only ID (여러 개 가능).
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import urllib.request
from pathlib import Path

REL = ("https://github.com/thewh1teagle/kokoro-onnx/releases/download/"
       "model-files-v1.0/")
FILES = {"kokoro-v1.0.onnx": 325532387, "voices-v1.0.bin": 28214398}


def fetch_model(d: Path) -> tuple[Path, Path]:
    d.mkdir(parents=True, exist_ok=True)
    for name, size in FILES.items():
        p = d / name
        if p.is_file() and p.stat().st_size == size:
            continue
        print(f"  모델 받는 중 {name} ({size/1e6:.0f}MB)…", flush=True)
        urllib.request.urlretrieve(REL + name, p)
        got = p.stat().st_size
        if got != size:
            sys.exit(f"[오류] {name} 크기가 다릅니다: {got} != {size}")
    return d / "kokoro-v1.0.onnx", d / "voices-v1.0.bin"


def read_tsv(p: Path) -> list[tuple[str, str]]:
    return [tuple(l.split("\t", 1)) for l in
            p.read_text(encoding="utf-8").splitlines() if l.strip()]


def read_pronounce(p: Path | None) -> dict[str, str]:
    out: dict[str, str] = {}
    if p is None or not p.is_file():
        return out
    for l in p.read_text(encoding="utf-8").splitlines():
        if l.strip() and not l.lstrip().startswith("#") and "\t" in l:
            a, b = l.split("\t", 1)
            out[a.strip()] = b.strip()
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description="Kokoro ONNX 로 줄마다 음성 생성")
    ap.add_argument("--script", required=True, type=Path)
    ap.add_argument("--pronounce", type=Path)
    ap.add_argument("--outdir", required=True, type=Path)
    ap.add_argument("--voice", default="am_onyx")
    ap.add_argument("--speed", type=float, default=1.0)
    ap.add_argument("--lang", default="en-us")
    ap.add_argument("--model-dir", type=Path,
                    default=Path.home() / ".cache" / "kokoro-onnx")
    ap.add_argument("--only", nargs="*", default=None,
                    help="이 ID 만 다시 만든다")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    rows = read_tsv(a.script)
    over = read_pronounce(a.pronounce)
    if a.only:
        unknown = set(a.only) - {p for p, _ in rows}
        if unknown:
            sys.exit(f"[오류] 대본에 없는 ID: {' '.join(sorted(unknown))}")
        rows = [r for r in rows if r[0] in set(a.only)]

    print(f"목소리 {a.voice} / 속도 {a.speed} / {len(rows)}줄"
          + (f" / 교정 {len(over)}줄" if over else ""))
    if a.dry_run:
        for pid, t in rows:
            mark = " (교정)" if pid in over else ""
            print(f"  {pid}  {len(over.get(pid, t)):3d}자{mark}")
        return

    model, voices = fetch_model(a.model_dir)
    import soundfile as sf                      # noqa: E402
    from kokoro_onnx import Kokoro              # noqa: E402

    k = Kokoro(str(model), str(voices))
    a.outdir.mkdir(parents=True, exist_ok=True)
    total = 0.0
    for pid, t in rows:
        text = over.get(pid, t)
        s, sr = k.create(text, voice=a.voice, speed=a.speed, lang=a.lang)
        wav = a.outdir / f"{pid}.wav"
        sf.write(wav, s, sr)
        mp3 = a.outdir / f"{pid}.mp3"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav),
                        "-ar", "44100", "-ac", "1", "-b:a", "192k", str(mp3)],
                       check=True)
        wav.unlink()
        d = len(s) / sr
        total += d
        print(f"  {pid}  {d:5.2f}초  {len(text)/d:5.1f}자/초")
    print(f"완료 {len(rows)}줄 / 합계 {total:.1f}초 ({total/60:.1f}분)")


if __name__ == "__main__":
    main()
