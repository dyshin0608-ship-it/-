"""Generate the YouTube metadata for one render, in English or Korean.

The channel ships one video per episode and localises only the text around it:
with no narration there is nothing to dub and nothing to re-cut, so a second
language costs a title, a description and a tag list. That is the whole reason
the no-dialogue format is worth the constraints it imposes.

Keeping the copy next to the render settings means a video and its upload text
cannot drift apart. It also stamps the two lines every upload on this channel
needs: what the video is, and the fact that nothing in it is third-party.

    python3 -m tools.metadata --algos bubble,heap,quick --mode rounds
    python3 -m tools.metadata --algos bubble,heap,quick --lang ko
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from visrace.algorithms import ALGORITHMS  # noqa: E402

LANGS = ("en", "ko")

#: Korean names for the algorithms. The English names stay on screen -- Korean
#: developers read "Quick Sort" as readily as "퀵 정렬" -- but the upload copy
#: is what Korean search actually matches against.
KO_LABELS = {
    "bubble": "버블 정렬",
    "insertion": "삽입 정렬",
    "selection": "선택 정렬",
    "cocktail": "칵테일 셰이커 정렬",
    "gnome": "그놈 정렬",
    "shell": "셸 정렬",
    "quick": "퀵 정렬",
    "merge": "병합 정렬",
    "heap": "힙 정렬",
}

SHAPE_WORDS = {
    "en": {
        "shuffle": "a random shuffle",
        "reverse": "a perfectly reversed array",
        "nearly": "an almost-sorted array",
        "fewunique": "an array with very few unique values",
    },
    "ko": {
        "shuffle": "무작위로 섞인 배열",
        "reverse": "완전히 거꾸로 된 배열",
        "nearly": "거의 정렬된 배열",
        "fewunique": "중복값이 아주 많은 배열",
    },
}

#: titles need a noun phrase, not a sentence fragment: "on An Almost-Sorted
#: Array" reads as a bug, which is how it first shipped
SHAPE_TITLES = {
    "en": {
        "shuffle": "Shuffled Input",
        "reverse": "Reversed Input",
        "nearly": "Almost-Sorted Input",
        "fewunique": "Duplicate-Heavy Input",
    },
    "ko": {
        "shuffle": "무작위 입력",
        "reverse": "역순 입력",
        "nearly": "거의 정렬된 입력",
        "fewunique": "중복 많은 입력",
    },
}

BASE_TAGS = {
    "en": ["sorting algorithms", "algorithm visualization", "computer science",
           "sorting visualized", "data structures", "programming", "coding",
           "satisfying", "sound of sorting"],
    "ko": ["정렬 알고리즘", "알고리즘 시각화", "컴퓨터공학", "자료구조",
           "코딩테스트", "프로그래밍", "알고리즘", "개발자", "정렬"],
}

CHECKLIST = {
    "en": """Before uploading, confirm:
  [ ] This video asks a different question from the last one (not the same
      template with different inputs). YouTube's "Generic or Repetitive
      Content" rule is judged across the channel, not per video.
  [ ] GenAI disclosure in YouTube Studio: tick it if this episode has the
      synthesised narration. YouTube's page does not say whether a generic
      synthetic narrator counts as "realistic", and it states plainly that
      disclosing "won't limit a video's audience or impact its eligibility
      to earn money" -- so there is nothing to gain by guessing no.
      A silent episode needs no disclosure: no real person, place or event
      is depicted.
  [ ] Audio is the generated track and the local narration only. No
      third-party music was added. (The bed is synthesised from code, not a
      generative model, so it is not the "AI generated music" the policy
      names -- but say so plainly if ever asked.)
  [ ] Thumbnail is this episode's rendered card, not a borrowed image.
  [ ] Event photographs, if any, are the public-domain or CC-BY files in the
      manifest, with the credit drawn on screen.
  [ ] Korean title and description added under Subtitles / Languages.
""",
    "ko": """업로드 전 확인:
  [ ] 이번 편의 질문이 지난 편과 다른가 (같은 템플릿에 입력만 바꾼 게 아닌가).
      '획일적·반복 콘텐츠' 정책은 영상 단위가 아니라 채널 단위로 판정됩니다.
  [ ] 생성형 AI 공개 설정: 내레이션이 들어간 편이면 체크하세요. 공식 문서는
      합성 내레이터가 '사실적'에 해당하는지 명시하지 않고, 공개해도
      "노출이나 수익 자격에 영향이 없다"고 적어두었으므로 안 할 이유가 없습니다.
      무음 편은 불필요합니다 (실존 인물·장소·사건을 묘사하지 않음).
  [ ] 오디오는 생성된 트랙과 로컬 내레이션만. 외부 음원을 추가하지 않았는가.
      (배경음은 생성형 모델이 아니라 코드로 합성한 것이라 정책이 말하는
      'AI 생성 음악'과는 다르지만, 질문받으면 그대로 설명하세요.)
  [ ] 썸네일은 이 에피소드의 렌더 카드. 외부 이미지가 아닌가.
  [ ] 사건 사진은 매니페스트의 퍼블릭 도메인·CC-BY 파일이고 출처가 화면에
      찍혀 있는가.
  [ ] 영어 제목·설명이 기본값으로 들어가 있는가.
""",
}


def _short(keys, lang):
    if lang == "ko":
        return [KO_LABELS[k] for k in keys]
    return [ALGORITHMS[k][0].replace(" Sort", "") for k in keys]


def titles(keys, mode, items, shape, lang="en"):
    short = _short(keys, lang)
    joined = " vs ".join(short)
    n = len(keys)
    if lang == "ko":
        if mode == "rounds":
            return [
                f"{joined} — 같은 연산 예산으로 누가 더 많이 정렬할까",
                f"정렬 알고리즘 {n}개, 연산 횟수를 똑같이 줬더니",
                f"{short[-1]} vs {short[0]}: {items}개, 동일 연산 예산",
            ]
        if shape != "shuffle":
            return [
                f"{joined} — {SHAPE_TITLES['ko'][shape]}에서는 누가 이길까",
                f"{SHAPE_WORDS['ko'][shape]}이 {short[0]}에 미치는 영향",
                f"정렬 {n}개 경주: {SHAPE_TITLES['ko'][shape]}",
            ]
        return [
            f"{joined} — 어떤 정렬이 가장 빠를까",
            f"{items}개 숫자, 정렬 알고리즘 {n}개의 경주",
            f"정렬 알고리즘 경주: {', '.join(short)}",
        ]

    if mode == "rounds":
        head = (f"{joined} — Same Ops Budget" if n <= 3
                else f"{n} Sorting Algorithms, One Budget")
        return [
            head,
            f"Which Sort Clears the Most Arrays? ({', '.join(short)})",
            f"{short[-1]} vs {short[0]}: {items} Items, Equal Operations",
        ]
    if shape != "shuffle":
        phrase = SHAPE_TITLES["en"][shape]
        return [
            f"{joined} on {phrase}",
            f"What {SHAPE_WORDS['en'][shape]} Does to {ALGORITHMS[keys[0]][0]}",
            f"{n} Sorts Race on {phrase}",
        ]
    return [
        f"{joined} — Which Sort Is Fastest?",
        f"{items} Items, {n} Algorithms, One Race",
        f"Sorting Race: {', '.join(short)}",
    ]


def description(keys, mode, items, shape, lang="en"):
    lines = []
    if lang == "ko":
        if mode == "rounds":
            lines.append(
                f"모든 알고리즘에 연산 횟수를 정확히 똑같이 줬습니다. 배열 하나를 "
                f"끝내면 곧바로 새 배열을 받기 때문에, 질문은 '누가 먼저 끝내나'가 "
                f"아니라 '같은 예산으로 {items}개짜리 배열을 몇 개나 정리하나'입니다.")
        else:
            lines.append(
                f"정렬 알고리즘 {len(keys)}개, 숫자 {items}개, "
                f"{SHAPE_WORDS['ko'][shape]} — 전부 똑같은 배열에서 시작합니다. "
                f"한 알고리즘의 연산 1회는 다른 알고리즘의 연산 1회와 같으므로, "
                f"도착 순서가 곧 실제 비용 차이입니다. 애니메이션 속도 조작이 "
                f"아닙니다.")
        lines += ["", "이번 영상에 나오는 알고리즘:"]
        for k in keys:
            lines.append(f"  {KO_LABELS[k]} ({ALGORITHMS[k][0]}) — {ALGORITHMS[k][2]}")
        lines += ["",
                  "막대 하나가 숫자 하나이고, 높을수록 큰 수입니다. 목표는 작은 수부터 "
                  "큰 수 순으로 세우는 것, 즉 '계단' 모양을 만드는 것입니다. "
                  "주황색은 지금 비교 중인 자리입니다.",
                  "",
                  "들리는 음의 높이는 그 순간 건드린 값입니다. 정렬이 끝나갈수록 "
                  "소리가 상행 음계처럼 올라갑니다. 화면과 소리가 같은 이벤트에서 "
                  "생성되므로, 이 소리는 배경음악이 아니라 데이터 그 자체입니다.",
                  "",
                  "화면과 소리 전부 이 채널을 위해 작성한 코드로 생성했습니다. "
                  "스톡 영상, 스톡 음원, 라이선스 샘플, 생성형 AI 영상·음성을 "
                  "일절 사용하지 않았습니다.",
                  "",
                  "#정렬알고리즘 #알고리즘 #컴퓨터공학 #코딩테스트 #프로그래밍"]
        return "\n".join(lines)

    if mode == "rounds":
        lines.append(
            f"Every algorithm here gets exactly the same number of operations. "
            f"When one finishes its array it immediately gets a fresh one, so the "
            f"question is not who finishes first but how many {items}-item arrays "
            f"each one can clear on the same budget.")
    else:
        lines.append(
            f"{len(keys)} sorting algorithms, {items} items, "
            f"{SHAPE_WORDS['en'][shape]} — and all of them start from the identical "
            f"array. One operation for one algorithm is one operation for every "
            f"other, so the finish order is the real cost difference, not an "
            f"artefact of the animation.")
    lines += ["", "In this run:"]
    for k in keys:
        label, _fn, big_o = ALGORITHMS[k]
        lines.append(f"  {label} — {big_o}")
    lines += ["",
              "Each bar is one number, taller meaning larger. The goal is to stand "
              "them smallest to largest — the staircase. Orange marks the positions "
              "being compared right now.",
              "",
              "The pitch you hear is the value being touched: a sorted array is a "
              "rising scale. The bars and the audio are generated from the same "
              "event stream, so the sound is the data, not a backing track.",
              "",
              "Everything on screen and in the audio is rendered from original code "
              "written for this channel. No stock footage, no stock music, no "
              "licensed samples, no generative-AI footage or voice.",
              "",
              "#sorting #algorithms #computerscience #programming"]
    return "\n".join(lines)


def tags(keys, mode, lang="en"):
    out = list(BASE_TAGS[lang])
    for k in keys:
        if lang == "ko":
            out += [KO_LABELS[k], ALGORITHMS[k][0].lower()]
        else:
            out += [ALGORITHMS[k][0].lower(), f"{k} sort"]
    out.append("알고리즘 비교" if lang == "ko" else "algorithm comparison")
    seen, kept, total = set(), [], 0
    for t in out:
        if t in seen:
            continue
        if total + len(t) + 2 > 480:          # YouTube counts the whole field
            break
        seen.add(t)
        kept.append(t)
        total += len(t) + 2
    return kept


def build(args):
    lang = getattr(args, "lang", "en")
    if lang not in LANGS:
        raise SystemExit(f"unknown language {lang!r}; choose from {list(LANGS)}")
    keys = [k.strip() for k in args.algos.split(",") if k.strip()]
    for k in keys:
        if k not in ALGORITHMS:
            raise SystemExit(f"unknown algorithm {k!r}")
    data = {
        "lang": lang,
        "titles": titles(keys, args.mode, args.items, args.shape, lang),
        "description": description(keys, args.mode, args.items, args.shape, lang),
        "tags": tags(keys, args.mode, lang),
    }
    if args.json:
        return json.dumps(data, indent=2, ensure_ascii=False)
    head = "제목 후보" if lang == "ko" else "TITLE OPTIONS"
    parts = [f"[{lang}] {head}", "-" * 40]
    for i, t in enumerate(data["titles"], 1):
        parts.append(f"{i}. {t}   ({len(t)} chars)")
    parts += ["", "설명" if lang == "ko" else "DESCRIPTION", "-" * 40,
              data["description"],
              "", "태그" if lang == "ko" else "TAGS", "-" * 40,
              ", ".join(data["tags"]),
              "", "체크리스트" if lang == "ko" else "CHECKLIST", "-" * 40,
              CHECKLIST[lang]]
    return "\n".join(parts)


def main(argv=None):
    p = argparse.ArgumentParser(prog="tools.metadata")
    p.add_argument("--algos", default="bubble,heap,quick")
    p.add_argument("--mode", default="race", choices=["race", "rounds"])
    p.add_argument("--items", type=int, default=48)
    p.add_argument("--shape", default="shuffle",
                   choices=["shuffle", "reverse", "nearly", "fewunique"])
    p.add_argument("--lang", default="en", choices=list(LANGS))
    p.add_argument("--json", action="store_true")
    p.add_argument("--out", default="")
    args = p.parse_args(argv)
    text = build(args)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"wrote {args.out}")
    else:
        print(text)


if __name__ == "__main__":
    main()
