#!/usr/bin/env bash
# 8편을 Charon 목소리로 마무리한다. 키가 생기면 이 파일 하나만 실행하면 된다.
# 모델과 목소리는 7편과 동일하게 고정. 절대 바꾸지 않는다.
set -euo pipefail
cd /home/user/-
D=narration/batches_ep8/charon
MODEL=gemini-2.5-flash-preview-tts
VOICE=Charon

echo "== 1/5  남은 묶음 생성 (03: C02~E03, 04: E04~G03) =="
python3 tools/gemini_tts_batch.py \
  --manifest narration/batches_ep8/MANIFEST.tsv --outdir "$D" \
  --model "$MODEL" --voice "$VOICE" \
  --filler "이상으로 오늘 내용을 마칩니다."

echo "== 2/5  줄 단위 분할 =="
python3 - <<'PY'
import json, subprocess, sys
D="narration/batches_ep8/charon"
for b in json.load(open(f"{D}/manifest.json")):
    r=subprocess.run([sys.executable,"tools/split_with_filler.py",b["file"],
        "--from",b["from"],"--to",b["to"],
        "--script","narration/ep8_script.tsv","--pronounce","narration/pronounce_ep8.tsv",
        "--outdir","audio_ep8","--filler","이상으로 오늘 내용을 마칩니다."],
        capture_output=True,text=True)
    if r.returncode: sys.exit(r.stdout+r.stderr)
    k=[l.strip() for l in r.stdout.splitlines() if "자동 선택" in l or "확인 필요" in l]
    print(f"  batch{b['batch']}  " + " | ".join(k))
PY

echo "== 3/5  앞뒤 묵음 정리 =="
python3 tools/trim_silence.py --script narration/ep8_script.tsv --audio audio_ep8 | tail -1

echo "== 4/5  검수 =="
python3 - <<'PY'
import subprocess
from pathlib import Path
import numpy as np
SR=22050
rows=dict(l.split("\t",1) for l in Path("narration/ep8_script.tsv").read_text(encoding="utf-8").splitlines() if l.strip())
over={}
for l in Path("narration/pronounce_ep8.tsv").read_text(encoding="utf-8").splitlines():
    if l.strip() and not l.lstrip().startswith("#") and "\t" in l:
        a,b=l.split("\t",1); over[a.strip()]=b.strip()
bad=[];cut=[];clip=[]
for pid,t in rows.items():
    raw=subprocess.run(["ffmpeg","-v","error","-i",f"audio_ep8/{pid}.mp3","-f","s16le",
        "-acodec","pcm_s16le","-ar",str(SR),"-ac","1","-"],capture_output=True,check=True).stdout
    a=np.abs(np.frombuffer(raw,dtype="<i2").astype(np.float32)/32768)
    d=a.size/SR; c=len(over.get(pid,t))/d
    if c<4.0 or c>9.5: bad.append((pid,round(c,1),round(d,1)))
    if a[-int(0.12*SR):].max()>0.06: cut.append(pid)
    if a[:int(0.03*SR)].max()>0.06: clip.append(pid)
print(f"  속도 벗어남 {bad or '없음'} / 끝 묻음 {cut or '없음'} / 앞 묻음 {clip or '없음'}")
PY

echo "== 5/5  합본 · 타임라인 · SRT =="
rm -rf final_ep8
python3 tools/build_final_ep.py --script narration/ep8_script.tsv --audio audio_ep8 --out final_ep8 | tail -8
echo "  대본 $(grep -c . narration/ep8_script.tsv)줄 / 타임라인 $(($(wc -l < final_ep8/timeline.csv)-1))줄 / SRT $(grep -c '\-\->' final_ep8/narration.srt)블록"
