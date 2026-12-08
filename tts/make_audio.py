#!/usr/bin/env python3
"""원고(script.txt) -> 내레이션 음성 파일.

문단별로 음성을 만들고, 사이에 쉼을 넣어 하나로 이어붙입니다.
중단되어도 이미 만든 문단은 다시 만들지 않습니다(요금/시간 절약).

엔진:
  silence    - 합성하지 않고 길이만 맞춘 무음. 조립 과정 점검용 (요금 0원)
  piper      - 무료 오프라인 신경망 TTS (설치 필요)
  openai     - OpenAI 음성 API (유료, 저렴)
  elevenlabs - ElevenLabs (유료, 품질 최상)
  google     - Google Cloud TTS (유료)

사용 예:
  python3 tts/make_audio.py --engine silence --out out/narration.mp3
  python3 tts/make_audio.py --engine piper --piper-model voices/en_US-ryan-high.onnx
  python3 tts/make_audio.py --engine openai --voice onyx --limit 3
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

try:
    import requests
except ImportError:
    requests = None

ENGINES = ("silence", "piper", "openai", "elevenlabs", "google")

# 합성 결과를 모두 이 형식으로 맞춘 뒤 이어붙입니다.
SAMPLE_RATE = 24000
CHANNELS = 1

ENV_KEYS = {
    "openai": "OPENAI_API_KEY",
    "elevenlabs": "ELEVENLABS_API_KEY",
    "google": "GOOGLE_TTS_API_KEY",
}

DEFAULT_VOICES = {
    "openai": "onyx",            # 낮고 차분한 남성 - 다큐멘터리에 어울림
    "elevenlabs": "21m00Tcm4TlvDq8ikWAM",
    "google": "en-US-Neural2-D",
}


def log(m: str) -> None:
    print(m, file=sys.stderr, flush=True)


class TTSError(Exception):
    """합성 실패. 재시도할 가치가 있는 오류."""


class SetupError(TTSError):
    """설정이 잘못된 경우(키 없음, 모델 파일 없음 등). 재시도해도 소용없음."""


# ---------------------------------------------------------------- 공통 도구
def need_ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise SetupError(
            "ffmpeg 이 없습니다. 설치하세요.\n"
            "  우분투/데비안 : sudo apt install ffmpeg\n"
            "  맥           : brew install ffmpeg\n"
            "  윈도우        : https://ffmpeg.org/download.html"
        )
    return exe


def run(cmd: list[str], what: str) -> None:
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise TTSError(f"{what} 실패 (종료코드 {p.returncode})\n{p.stderr[-800:]}")


def duration_sec(path: Path) -> float:
    exe = shutil.which("ffprobe")
    if not exe:
        return 0.0
    p = subprocess.run(
        [exe, "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(path)],
        capture_output=True, text=True,
    )
    try:
        return float(p.stdout.strip())
    except ValueError:
        return 0.0


def normalize_to_wav(src: Path, dst: Path) -> None:
    """어떤 형식이든 같은 규격의 WAV 로 변환(이어붙이기 전 필수)."""
    run([need_ffmpeg(), "-y", "-loglevel", "error", "-i", str(src),
         "-ar", str(SAMPLE_RATE), "-ac", str(CHANNELS),
         "-c:a", "pcm_s16le", str(dst)], f"변환({src.name})")


def make_silence(path: Path, seconds: float) -> None:
    run([need_ffmpeg(), "-y", "-loglevel", "error",
         "-f", "lavfi", "-i", f"anullsrc=r={SAMPLE_RATE}:cl=mono",
         "-t", f"{max(0.01, seconds):.3f}", "-c:a", "pcm_s16le", str(path)],
        "무음 생성")


def read_paragraphs(path: Path) -> list[str]:
    if not path.exists():
        raise TTSError(f"원고 파일이 없습니다: {path}")
    text = path.read_text(encoding="utf-8")
    paras = [re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n\s*\n", text)]
    paras = [p for p in paras if p]
    if not paras:
        raise TTSError(f"원고가 비어 있습니다: {path}\n문단은 빈 줄로 구분하세요.")
    return paras


def word_count(s: str) -> int:
    return len(re.findall(r"\b[\w'.-]+\b", s))


# ---------------------------------------------------------------- 엔진들
def synth_silence(text: str, out: Path, args: argparse.Namespace) -> None:
    """실제 합성 없이 예상 길이만큼 무음을 만듭니다. 조립 점검용."""
    make_silence(out, word_count(text) / max(60, args.wpm) * 60)


def synth_piper(text: str, out: Path, args: argparse.Namespace) -> None:
    model = args.piper_model
    if not model:
        raise SetupError(
            "--piper-model 로 음성 모델(.onnx) 경로를 지정하세요.\n"
            "모델은 https://huggingface.co/rhasspy/piper-voices 에서 받습니다.\n"
            "  예: en_US-ryan-high.onnx 와 en_US-ryan-high.onnx.json 두 파일"
        )
    if not Path(model).exists():
        raise SetupError(f"Piper 모델 파일이 없습니다: {model}")

    exe = shutil.which("piper")
    cmd = ([exe] if exe else [sys.executable, "-m", "piper"])
    cmd += ["--model", model, "--output_file", str(out)]
    try:
        p = subprocess.run(cmd, input=text, capture_output=True, text=True)
    except FileNotFoundError as e:
        raise TTSError(
            "piper 를 찾을 수 없습니다. 설치하세요:  pip install piper-tts"
        ) from e
    if p.returncode != 0 or not out.exists():
        # 구버전은 --output-file (하이픈) 을 씁니다.
        alt = [c.replace("--output_file", "--output-file") for c in cmd]
        p2 = subprocess.run(alt, input=text, capture_output=True, text=True)
        if p2.returncode != 0 or not out.exists():
            raise TTSError(
                f"piper 실행 실패.\n{(p.stderr or '')[-500:]}\n{(p2.stderr or '')[-500:]}"
            )


def _post(url: str, headers: dict, payload: dict, engine: str) -> "requests.Response":
    if requests is None:
        raise SetupError("requests 가 필요합니다:  pip install requests")
    try:
        r = requests.post(url, headers=headers, json=payload, timeout=180)
    except Exception as e:
        raise TTSError(f"[{engine}] 네트워크 오류: {e}") from e
    if r.status_code >= 400:
        hint = ""
        if r.status_code in (401, 403):
            hint = f"\nAPI 키를 확인하세요 (환경변수 {ENV_KEYS.get(engine)})."
        elif r.status_code == 429:
            hint = "\n요청이 너무 많습니다. --rpm 을 낮추세요."
        raise TTSError(f"[{engine}] API 오류 {r.status_code}: {r.text[:400]}{hint}")
    return r


def synth_openai(text: str, out: Path, args: argparse.Namespace) -> None:
    key = require_key("openai")
    r = _post(
        "https://api.openai.com/v1/audio/speech",
        {"Authorization": f"Bearer {key}"},
        {"model": args.model or "gpt-4o-mini-tts",
         "voice": args.voice or DEFAULT_VOICES["openai"],
         "input": text, "response_format": "wav"},
        "openai",
    )
    out.write_bytes(r.content)


def synth_elevenlabs(text: str, out: Path, args: argparse.Namespace) -> None:
    key = require_key("elevenlabs")
    voice = args.voice or DEFAULT_VOICES["elevenlabs"]
    r = _post(
        f"https://api.elevenlabs.io/v1/text-to-speech/{voice}",
        {"xi-api-key": key},
        {"text": text, "model_id": args.model or "eleven_multilingual_v2"},
        "elevenlabs",
    )
    out.write_bytes(r.content)


def synth_google(text: str, out: Path, args: argparse.Namespace) -> None:
    key = require_key("google")
    voice = args.voice or DEFAULT_VOICES["google"]
    r = _post(
        f"https://texttospeech.googleapis.com/v1/text:synthesize?key={key}",
        {},
        {"input": {"text": text},
         "voice": {"languageCode": "-".join(voice.split("-")[:2]), "name": voice},
         "audioConfig": {"audioEncoding": "LINEAR16", "sampleRateHertz": SAMPLE_RATE}},
        "google",
    )
    data = r.json().get("audioContent")
    if not data:
        raise TTSError(f"[google] 음성 데이터가 없습니다: {r.text[:300]}")
    out.write_bytes(base64.b64decode(data))


# 엔진이 내놓는 원시 파일 형식. ffmpeg 는 쓸 때 확장자로 형식을 판단합니다.
RAW_EXT = {
    "silence": ".wav",
    "piper": ".wav",
    "openai": ".wav",
    "elevenlabs": ".mp3",
    "google": ".wav",
}

SYNTH = {
    "silence": synth_silence,
    "piper": synth_piper,
    "openai": synth_openai,
    "elevenlabs": synth_elevenlabs,
    "google": synth_google,
}


def require_key(engine: str) -> str:
    env = ENV_KEYS[engine]
    key = (os.environ.get(env) or "").strip()
    if not key:
        raise SetupError(
            f"API 키가 없습니다. 환경변수 {env} 를 설정하세요.\n"
            f"  .env 파일에 {env}=발급받은키  로 적거나\n"
            f"  export {env}='발급받은키'\n\n"
            f"키 없이 조립 과정만 확인하려면:  --engine silence"
        )
    return key


# ---------------------------------------------------------------- 본체
def build(args: argparse.Namespace) -> int:
    need_ffmpeg()
    paras = read_paragraphs(Path(args.script))
    if args.limit:
        paras = paras[: args.limit]
        log(f"  --limit 적용: 앞 {len(paras)}문단만")

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    work = out_path.parent / (out_path.stem + "_parts")
    work.mkdir(parents=True, exist_ok=True)

    total_words = sum(word_count(p) for p in paras)
    log("")
    log("=" * 56)
    log(f"  엔진      : {args.engine}")
    if args.engine != "silence":
        log(f"  음성      : {args.voice or DEFAULT_VOICES.get(args.engine, '(모델 기본)')}")
    log(f"  문단      : {len(paras)}개 / {total_words:,}단어")
    log(f"  문단 간 쉼 : {args.pause}초")
    log(f"  출력      : {out_path}")
    if args.engine == "silence":
        log("  ※ silence 엔진: 실제 음성이 아닌 무음입니다. 요금 0원.")
    elif args.engine != "piper":
        log("  ※ 유료 API 입니다. 먼저 --limit 3 으로 시험하세요.")
    log("=" * 56)

    min_interval = 60.0 / args.rpm if args.rpm > 0 else 0.0
    last_call = 0.0
    made = reused = 0

    seg_files: list[Path] = []
    for i, para in enumerate(paras, 1):
        tag = hashlib.md5(f"{args.engine}|{args.voice}|{para}".encode()).hexdigest()[:10]
        seg = work / f"{i:03d}_{tag}.wav"

        if seg.exists() and seg.stat().st_size > 1000 and not args.fresh:
            reused += 1
        else:
            if min_interval and args.engine not in ("silence", "piper"):
                wait = min_interval - (time.monotonic() - last_call)
                if wait > 0:
                    time.sleep(wait)
            raw = work / f".raw_{i:03d}{RAW_EXT[args.engine]}"
            for attempt in range(1, args.retries + 1):
                try:
                    SYNTH[args.engine](para, raw, args)
                    last_call = time.monotonic()
                    break
                except SetupError as e:
                    log(f"\n[설정 오류] {i}번 문단에서 중단\n{e}\n")
                    return 2
                except TTSError as e:
                    if attempt == args.retries:
                        log(f"\n[오류] {i}번 문단 합성 실패\n{e}\n")
                        log("이미 만든 문단은 남아 있습니다. 문제를 고친 뒤 같은 명령을 다시 실행하세요.")
                        return 1
                    back = min(30.0, 2.0 ** attempt)
                    log(f"  {i}번 문단 재시도 {attempt}/{args.retries} ({back:.0f}초 후): {str(e)[:120]}")
                    time.sleep(back)
            normalize_to_wav(raw, seg)
            raw.unlink(missing_ok=True)
            made += 1
            if (made + reused) % 5 == 0 or i == len(paras):
                log(f"  진행 {i}/{len(paras)}")
        seg_files.append(seg)

    # ---- 쉼을 끼워 이어붙이기 ----
    gap = work / "_gap.wav"
    make_silence(gap, args.pause)
    head = work / "_head.wav"
    make_silence(head, args.lead_in)

    listing = work / "_concat.txt"
    lines = [f"file '{head.resolve()}'"]
    for n, seg in enumerate(seg_files):
        lines.append(f"file '{seg.resolve()}'")
        if n < len(seg_files) - 1:
            lines.append(f"file '{gap.resolve()}'")
    lines.append(f"file '{head.resolve()}'")
    listing.write_text("\n".join(lines) + "\n", encoding="utf-8")

    merged = work / "_merged.wav"
    run([need_ffmpeg(), "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
         "-i", str(listing), "-ar", str(SAMPLE_RATE), "-ac", str(CHANNELS),
         "-c:a", "pcm_s16le", str(merged)], "이어붙이기")

    # ---- 음량 정규화 후 최종 출력 ----
    filters = "loudnorm=I=-16:TP=-1.5:LRA=11" if args.normalize else "anull"
    if out_path.suffix.lower() == ".mp3":
        codec = ["-c:a", "libmp3lame", "-b:a", "192k"]
    elif out_path.suffix.lower() in (".m4a", ".aac"):
        codec = ["-c:a", "aac", "-b:a", "192k"]
    else:
        codec = ["-c:a", "pcm_s16le"]
    run([need_ffmpeg(), "-y", "-loglevel", "error", "-i", str(merged),
         "-af", filters, *codec, str(out_path)], "최종 인코딩")

    dur = duration_sec(out_path)
    size_mb = out_path.stat().st_size / 1_048_576
    log("")
    log("=" * 56)
    log("  완료")
    log("=" * 56)
    log(f"  새로 만든 문단 : {made}개" + (f" / 재사용 {reused}개" if reused else ""))
    log(f"  길이          : {int(dur // 60)}분 {int(dur % 60):02d}초")
    log(f"  크기          : {size_mb:.1f} MB")
    log(f"  파일          : {out_path.resolve()}")
    if args.engine == "silence":
        log("\n  ※ 이 파일은 무음입니다. 실제 음성은 --engine piper 또는 openai 로 만드세요.")
    log(f"  문단별 파일   : {work.resolve()}  (지우면 처음부터 다시 만듭니다)")
    log("=" * 56)

    manifest = out_path.with_suffix(".manifest.json")
    manifest.write_text(json.dumps({
        "engine": args.engine, "voice": args.voice,
        "paragraphs": len(paras), "words": total_words,
        "duration_sec": round(dur, 2), "pause_sec": args.pause,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python3 tts/make_audio.py",
        description="원고를 내레이션 음성 파일로 만듭니다.",
    )
    ap.add_argument("--script", default="tts/script.txt", help="원고 파일 (문단은 빈 줄로 구분)")
    ap.add_argument("--out", default="out/narration.mp3", help="출력 파일 (.mp3/.wav/.m4a)")
    ap.add_argument("--engine", default="silence", choices=ENGINES, help="합성 엔진")
    ap.add_argument("--voice", help="음성 이름/ID (엔진별로 다름)")
    ap.add_argument("--model", help="모델 이름 (openai/elevenlabs)")
    ap.add_argument("--piper-model", help="Piper 음성 모델 .onnx 경로")
    ap.add_argument("--pause", type=float, default=0.65, help="문단 사이 쉼(초). 기본 0.65")
    ap.add_argument("--lead-in", type=float, default=0.4, help="앞뒤 여백(초). 기본 0.4")
    ap.add_argument("--wpm", type=int, default=155, help="silence 엔진의 가정 속도(분당 단어)")
    ap.add_argument("--rpm", type=int, default=20, help="API 분당 최대 요청 수")
    ap.add_argument("--retries", type=int, default=3, help="문단별 재시도 횟수")
    ap.add_argument("--limit", type=int, help="앞 N문단만 (시험용)")
    ap.add_argument("--fresh", action="store_true", help="기존 문단 파일을 무시하고 다시 만들기")
    ap.add_argument("--no-normalize", dest="normalize", action="store_false",
                    help="음량 정규화 끄기")
    args = ap.parse_args(argv)

    if args.limit is not None and args.limit < 1:
        log("--limit 은 1 이상이어야 합니다.")
        return 2
    if args.pause < 0 or args.lead_in < 0:
        log("--pause / --lead-in 은 0 이상이어야 합니다.")
        return 2

    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass

    try:
        return build(args)
    except TTSError as e:
        log(f"\n[오류]\n{e}\n")
        return 2
    except KeyboardInterrupt:
        log("\n중단했습니다. 같은 명령을 다시 실행하면 이어서 진행합니다.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
