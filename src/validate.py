"""생성 결과를 규칙에 맞게 검사합니다.

AI 가 지시를 어기는 일은 흔합니다. 이 모듈이 그걸 잡아
'경고' 열에 적어 주므로, 사람이 그 행만 확인하면 됩니다.
"""
from __future__ import annotations

import re

from .config import Config

HANGUL_OR_ALNUM = re.compile(r"[0-9A-Za-z가-힣]")
EMOJI_ISH = re.compile(
    "[\U0001F000-\U0001FAFF\U00002600-\U000027BF\U0001F1E6-\U0001F1FF←-⇿⬀-⯿]"
)


# 실제 마크다운 문법만 탐지합니다.
# '- 항목' 같은 글머리표는 상세설명에서 자연스러운 표현이므로 잡지 않습니다.
MARKDOWN_ISH = re.compile(
    r"\*\*|__|(^|\n)\s{0,3}#{1,6}\s|\[[^\]]+\]\([^)]*\)|```|(^|\n)\s{0,3}>\s"
)


def _special_chars(text: str, allowed: str) -> list[str]:
    """허용 목록에 없는 특수문자를 찾습니다(공백은 허용)."""
    bad: list[str] = []
    for ch in text:
        if ch.isspace() or HANGUL_OR_ALNUM.match(ch) or ch in allowed:
            continue
        if ch not in bad:
            bad.append(ch)
    return bad


def _repeated_words(name: str) -> list[str]:
    """상품명 안에서 2번 이상 나오는 단어(2자 이상)."""
    words = [w for w in re.split(r"\s+", name) if len(w) >= 2]
    seen: dict[str, int] = {}
    for w in words:
        seen[w] = seen.get(w, 0) + 1
    return [w for w, n in seen.items() if n > 1]


def validate(cfg: Config, name: str, desc: str, tags: list[str]) -> list[str]:
    """경고 메시지 목록을 반환합니다. 빈 목록이면 통과."""
    warns: list[str] = []

    # ---- 상품명 ----
    if not name:
        warns.append("상품명이 비어 있음")
    else:
        n = len(name)
        if n > cfg.hard_max_chars:
            warns.append(f"상품명 {n}자: 시스템 상한 {cfg.hard_max_chars}자 초과")
        elif n > cfg.max_chars:
            warns.append(f"상품명 {n}자: 권장 {cfg.max_chars}자 초과")

        hits = [p for p in cfg.banned_phrases if p and p in name]
        if hits:
            warns.append("상품명 금지어 포함: " + ", ".join(hits))

        bad = _special_chars(name, cfg.allowed_special_chars)
        if bad:
            warns.append("상품명 허용외 특수문자: " + " ".join(bad))

        if EMOJI_ISH.search(name):
            warns.append("상품명에 이모지 포함")

        rep = _repeated_words(name)
        if rep:
            warns.append("상품명 단어 중복: " + ", ".join(rep))

        if " " not in name and len(name) > 12:
            warns.append("상품명에 띄어쓰기가 없음(검색 분리 불리)")

    # ---- 상세설명 ----
    if not desc:
        warns.append("상세설명이 비어 있음")
    else:
        d = len(desc)
        if d < cfg.desc_min_chars:
            warns.append(f"상세설명 {d}자: 최소 {cfg.desc_min_chars}자 미달")
        elif d > cfg.desc_max_chars:
            warns.append(f"상세설명 {d}자: 최대 {cfg.desc_max_chars}자 초과")
        if re.search(r"</?[a-zA-Z][^>]*>", desc):
            warns.append("상세설명에 HTML 태그 포함")
        if MARKDOWN_ISH.search(desc):
            warns.append("상세설명에 마크다운 문법 포함")

    # ---- 태그 ----
    if not tags:
        warns.append("태그가 비어 있음")
    else:
        if len(tags) != cfg.tag_count:
            warns.append(f"태그 {len(tags)}개: {cfg.tag_count}개와 다름")
        lowered = [t.lower() for t in tags]
        dups = {t for t in lowered if lowered.count(t) > 1}
        if dups:
            warns.append("태그 중복: " + ", ".join(sorted(dups)))
        for t in tags:
            if "#" in t or _special_chars(t, ""):
                warns.append(f"태그 특수문자 포함: {t}")
                break
        too_long = [t for t in tags if len(t) > 15]
        if too_long:
            warns.append("태그 15자 초과: " + ", ".join(too_long))

    return warns
