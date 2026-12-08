"""AI 에게 보낼 프롬프트를 만듭니다.

상품명 구성 원칙은 config.yaml 로 조절되며, 아래 구조는
'핵심 키워드 + 브랜드 + 상품 특징 + 옵션 + 수량/용량' 통념을 따릅니다.
⚠️ 네이버 공식 기준은 변할 수 있으니 생성 후 반드시
   스마트스토어센터 > 상품명 검색품질 체크 로 검증하세요.
"""
from __future__ import annotations

from .config import Config

SYSTEM_PROMPT = """당신은 네이버 스마트스토어 상품 등록 전문가입니다.
주어진 상품 정보로 검색에 잘 노출되는 상품명, 상세설명, 검색 태그를 만듭니다.

반드시 아래 JSON 형식만 출력하세요. 설명, 인사말, 코드블록 표시를 붙이지 마세요.
{
  "product_name": "상품명",
  "description": "상세설명",
  "tags": ["태그1", "태그2"]
}
"""


def build_user_prompt(cfg: Config, item: dict[str, str]) -> str:
    """한 상품에 대한 지시문을 만듭니다."""
    lines: list[str] = ["## 상품 정보"]
    labels = {
        "raw_name": "원본 상품명",
        "category": "카테고리",
        "brand": "브랜드",
        "features": "특징",
        "options": "옵션",
        "price": "가격",
    }
    for key, label in labels.items():
        val = (item.get(key) or "").strip()
        if val:
            lines.append(f"- {label}: {val}")

    banned = ", ".join(cfg.banned_phrases) if cfg.banned_phrases else "없음"

    lines += [
        "",
        "## 상품명 규칙",
        f"1. 전체 {cfg.max_chars}자 이내. 이 길이를 넘기지 마세요.",
        "2. 구성 순서: 핵심 키워드 + 브랜드 + 상품 특징 + 옵션(색상/사이즈) + 수량/용량",
        "3. 검색량이 많을 핵심 키워드를 맨 앞에 배치하세요.",
        "4. 네이버 검색은 띄어쓰기로 단어를 구분합니다. 단어 사이를 띄어쓰세요.",
        "5. 같은 단어를 반복하지 마세요. 키워드 반복은 노출 페널티 대상입니다.",
        f"6. 다음 표현은 절대 넣지 마세요(정책 위반 소지): {banned}",
        f"7. 특수문자는 {cfg.allowed_special_chars} 외에는 쓰지 마세요. 이모지 금지.",
        "8. 상품과 관련 없는 키워드를 끼워넣지 마세요.",
        "",
        "## 상세설명 규칙",
        f"1. {cfg.desc_min_chars}자 이상 {cfg.desc_max_chars}자 이내의 한국어 평문.",
        "2. 구성: 한 줄 요약 → 주요 특징 3~5개 → 사용 방법이나 추천 상황 → 배송·주의사항.",
        "3. HTML 태그, 마크다운 기호를 쓰지 마세요. 줄바꿈은 \\n 으로 표현하세요.",
        "4. 사실만 쓰세요. 주어진 정보에 없는 성능, 수치, 인증, 원산지를 만들어내지 마세요.",
        "5. 의학적 효능이나 과장 표현('최고', '유일한')을 쓰지 마세요.",
        "",
        "## 태그 규칙",
        f"1. 정확히 {cfg.tag_count}개.",
        "2. 각 태그는 공백 없는 단어 또는 붙여쓴 복합어. 2~15자.",
        "3. 구매자가 실제로 검색할 말로 쓰세요. 상품명과 완전히 겹치지 않게 변형을 섞으세요.",
        "4. 중복 금지. 특수문자와 해시(#) 금지.",
        "",
        "위 JSON 형식만 출력하세요.",
    ]
    return "\n".join(lines)
