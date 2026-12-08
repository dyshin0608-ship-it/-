# 내레이션 음성 생성기

원고(`script.txt`)를 넣으면 문단별로 음성을 만들고, 사이에 쉼을 넣어 하나의 MP3로 이어붙입니다.

현재 원고: **48문단 / 1,109단어 / 음성 약 7분 09초** (쉼 포함 7분 40초)

---

## 1. 지금 바로 확인 (요금 0원, 설치 불필요)

```bash
python3 tts/make_audio.py --engine silence --out out/narration.mp3
```

`silence` 엔진은 **실제 음성 대신 예상 길이만큼 무음**을 만듭니다.
문단 분리, 쉼 삽입, 이어붙이기, 음량 정규화, MP3 인코딩이 제대로 되는지 확인하는 용도입니다.
영상 편집기에 넣어 타이밍만 맞춰보는 데도 쓸 수 있습니다.

---

## 2. 실제 음성 만들기

### 방법 A: Piper — 무료, 오프라인, 품질 괜찮음 ← 추천

```bash
pip install piper-tts
```

음성 모델을 받습니다 (https://huggingface.co/rhasspy/piper-voices).
`.onnx` 와 `.onnx.json` **두 파일을 같은 폴더에** 두어야 합니다.

영어 다큐멘터리 내레이션에 어울리는 음성:

| 모델 | 특징 |
|---|---|
| `en_US-ryan-high` | 낮은 남성, 차분함 ← 이 원고에 가장 어울림 |
| `en_US-lessac-high` | 중성적, 발음 선명 |
| `en_GB-alan-medium` | 영국식 남성 |

```bash
python3 tts/make_audio.py \
  --engine piper \
  --piper-model voices/en_US-ryan-high.onnx \
  --out out/narration.mp3
```

- 비용 0원, 인터넷 불필요, 분량 제한 없음
- 7분 원고가 보통 PC에서 수 분 안에 끝납니다

### 방법 B: OpenAI — 유료지만 저렴, 품질 좋음

```bash
export OPENAI_API_KEY='발급받은키'
python3 tts/make_audio.py --engine openai --voice onyx --limit 3 --out out/시험.mp3
```

음성: `onyx`(낮은 남성, 다큐멘터리용), `alloy`, `echo`, `fable`, `nova`, `shimmer`

### 방법 C: ElevenLabs — 품질 최상, 가장 비쌈

```bash
export ELEVENLABS_API_KEY='발급받은키'
python3 tts/make_audio.py --engine elevenlabs --voice <voice_id> --out out/narration.mp3
```

**유료 엔진은 반드시 `--limit 3` 으로 먼저 시험하세요.** 품질과 요금을 확인한 뒤 전체를 돌리세요.

---

## 3. 중단되어도 괜찮습니다

문단별 음성이 `out/narration_parts/` 에 저장됩니다.
**같은 명령을 다시 실행하면 이미 만든 문단은 건너뜁니다.** 유료 API를 쓸 때 요금이 두 번 나가지 않습니다.

```bash
python3 tts/make_audio.py --engine silence --out out/narration.mp3   # 재사용 48개
python3 tts/make_audio.py --engine silence --out out/narration.mp3 --fresh   # 처음부터
```

원고를 고치면 그 문단만 자동으로 다시 만듭니다(내용 해시로 판별).

---

## 4. 자주 쓰는 옵션

| 옵션 | 뜻 |
|---|---|
| `--limit 3` | 앞 3문단만 — **유료 엔진 첫 실행에 필수** |
| `--pause 0.8` | 문단 사이 쉼(초). 기본 0.65. 느리게 하려면 늘리기 |
| `--lead-in 0.4` | 앞뒤 여백(초) |
| `--out out/a.wav` | WAV로 출력 (편집용 무손실) |
| `--no-normalize` | 음량 정규화 끄기 |
| `--rpm 10` | API 분당 요청 제한 (429 날 때 낮추기) |
| `--fresh` | 기존 문단 무시하고 다시 만들기 |

음량은 기본적으로 `loudnorm` 으로 **-16 LUFS**(유튜브 권장 수준)에 맞춥니다.

---

## 5. 원고 고치기

`tts/script.txt` 를 열어 고칩니다. **문단은 빈 줄로 구분**합니다.

TTS가 잘 읽도록 쓰는 요령:
- 숫자는 **말로 풀어쓰기** — `$31,500` 보다 `thirty-one thousand five hundred dollars`
- 약어는 점을 찍기 — `D.C.`
- 분수는 말로 — `one eighth of a dollar`
- 한 문단은 2~3문장. 너무 길면 숨이 가쁘게 들립니다

현재 원고는 이미 이 규칙에 맞게 쓰여 있습니다.

---

## 6. 사실 확인 기록

원고에 실존 인물의 사망 서술이 있어 배포 전 확인했습니다.

> **Warren Buffett 사망: 2026년 12월 1일, 96세 — 사실로 확인됨**
> 버크셔 해서웨이 공식 발표문: https://www.berkshirehathaway.com/news/dec0126.pdf
> 당시 이사회 의장은 Howard Buffett, CEO는 Greg Abel.

원고는 "died in December 2026" 이라고만 적혀 있어 사실과 어긋나지 않습니다.
더 정확히 하려면 "died on December first, two thousand twenty-six, at the age of ninety-six" 로 바꿀 수 있습니다.

**실존 인물·기업을 다루는 내레이션은 음성으로 만들기 전에 날짜와 숫자를 반드시 확인하세요.**
음성 콘텐츠는 출처 표기가 어려워서 틀리면 정정이 거의 불가능합니다.

---

## 7. 알려진 한계

- **실제 합성 엔진으로 호출해 본 적이 없습니다.** 이 컨테이너에 TTS 엔진을 설치할 권한이 없어, `silence` 엔진으로 조립 과정 전체(48문단 분리 → 규격 통일 → 쉼 삽입 → 이어붙이기 → 음량 정규화 → MP3)만 검증했습니다. Piper·OpenAI·ElevenLabs·Google 호출 코드는 작성돼 있지만 미검증입니다. **첫 실행은 `--limit 3` 으로 하세요.**
- 최종 MP3는 48kHz로 나옵니다(`loudnorm` 필터가 EBU R128 기준인 48kHz로 리샘플링). 유튜브 업로드에 문제 없습니다.
- 문단 안에서는 쉼을 조절할 수 없습니다. 더 세밀하게 끊으려면 원고에서 문단을 쪼개세요.
