"""AI 공급자별 호출 계층.

REST API를 직접 호출합니다(SDK 3개를 깔지 않아도 되도록).
mock 공급자는 API 키 없이 전체 파이프라인을 점검하기 위한 가짜 생성기입니다.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass

import requests

TIMEOUT = 120


@dataclass
class Result:
    text: str
    in_tokens: int = 0
    out_tokens: int = 0


class ProviderError(Exception):
    """API 호출 실패. retryable=True 면 재시도 대상."""

    def __init__(self, message: str, retryable: bool = False, status: int | None = None):
        super().__init__(message)
        self.retryable = retryable
        self.status = status


RETRYABLE_STATUS = {408, 409, 425, 429, 500, 502, 503, 504, 529}


def _check(resp: requests.Response, provider: str) -> None:
    if resp.status_code < 400:
        return
    body = resp.text[:600]
    sc = resp.status_code
    if sc in (401, 403):
        raise ProviderError(
            f"[{provider}] 인증 실패 ({sc}). API 키가 틀렸거나 권한이 없습니다.\n"
            f"키를 다시 확인하세요. 응답: {body}",
            retryable=False,
            status=sc,
        )
    if sc == 404:
        raise ProviderError(
            f"[{provider}] 모델을 찾을 수 없습니다 (404).\n"
            f"config.yaml 의 models.{provider} 값을 확인하세요.\n"
            f"사용 가능한 모델 목록:  python3 -m src.main --list-models --provider {provider}\n"
            f"응답: {body}",
            retryable=False,
            status=sc,
        )
    if sc == 429:
        raise ProviderError(
            f"[{provider}] 요청이 너무 많습니다 (429). config.yaml 의 rate_limit.rpm 을 낮추세요.\n"
            f"응답: {body}",
            retryable=True,
            status=sc,
        )
    raise ProviderError(
        f"[{provider}] API 오류 {sc}: {body}",
        retryable=sc in RETRYABLE_STATUS,
        status=sc,
    )


def _post(url: str, headers: dict, payload: dict, provider: str) -> dict:
    try:
        resp = requests.post(url, headers=headers, json=payload, timeout=TIMEOUT)
    except requests.Timeout as e:
        raise ProviderError(f"[{provider}] 응답 시간 초과", retryable=True) from e
    except requests.RequestException as e:
        raise ProviderError(f"[{provider}] 네트워크 오류: {e}", retryable=True) from e
    _check(resp, provider)
    try:
        return resp.json()
    except ValueError as e:
        raise ProviderError(
            f"[{provider}] 응답이 JSON이 아닙니다: {resp.text[:300]}", retryable=True
        ) from e


def _get(url: str, headers: dict, provider: str) -> dict:
    try:
        resp = requests.get(url, headers=headers, timeout=TIMEOUT)
    except requests.RequestException as e:
        raise ProviderError(f"[{provider}] 네트워크 오류: {e}", retryable=True) from e
    _check(resp, provider)
    return resp.json()


# --------------------------------------------------------------------------
# Gemini
# --------------------------------------------------------------------------
GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"


def call_gemini(model: str, api_key: str, system: str, user: str) -> Result:
    url = f"{GEMINI_BASE}/models/{model}:generateContent"
    payload = {
        "system_instruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": user}]}],
        "generationConfig": {"temperature": 0.4, "responseMimeType": "application/json"},
    }
    data = _post(url, {"x-goog-api-key": api_key}, payload, "gemini")

    cands = data.get("candidates") or []
    if not cands:
        fb = data.get("promptFeedback", {})
        raise ProviderError(
            f"[gemini] 생성 결과가 없습니다. 안전필터에 걸렸을 수 있습니다: {fb}",
            retryable=False,
        )
    parts = (cands[0].get("content") or {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts)
    usage = data.get("usageMetadata") or {}
    return Result(
        text=text,
        in_tokens=int(usage.get("promptTokenCount") or 0),
        out_tokens=int(usage.get("candidatesTokenCount") or 0),
    )


def list_gemini(api_key: str) -> list[str]:
    data = _get(f"{GEMINI_BASE}/models", {"x-goog-api-key": api_key}, "gemini")
    out = []
    for m in data.get("models", []):
        methods = m.get("supportedGenerationMethods") or []
        if "generateContent" in methods:
            out.append(str(m.get("name", "")).replace("models/", ""))
    return sorted(out)


# --------------------------------------------------------------------------
# OpenAI
# --------------------------------------------------------------------------
def call_openai(model: str, api_key: str, system: str, user: str) -> Result:
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": 0.4,
        "response_format": {"type": "json_object"},
    }
    data = _post(
        "https://api.openai.com/v1/chat/completions",
        {"Authorization": f"Bearer {api_key}"},
        payload,
        "openai",
    )
    choices = data.get("choices") or []
    if not choices:
        raise ProviderError("[openai] 생성 결과가 없습니다.", retryable=True)
    text = (choices[0].get("message") or {}).get("content") or ""
    usage = data.get("usage") or {}
    return Result(
        text=text,
        in_tokens=int(usage.get("prompt_tokens") or 0),
        out_tokens=int(usage.get("completion_tokens") or 0),
    )


def list_openai(api_key: str) -> list[str]:
    data = _get(
        "https://api.openai.com/v1/models",
        {"Authorization": f"Bearer {api_key}"},
        "openai",
    )
    return sorted(str(m.get("id", "")) for m in data.get("data", []))


# --------------------------------------------------------------------------
# Anthropic
# --------------------------------------------------------------------------
ANTHROPIC_HEADERS_EXTRA = {"anthropic-version": "2023-06-01"}


def call_anthropic(model: str, api_key: str, system: str, user: str) -> Result:
    payload = {
        "model": model,
        "max_tokens": 2048,
        "temperature": 0.4,
        "system": system,
        "messages": [{"role": "user", "content": user}],
    }
    headers = {"x-api-key": api_key, **ANTHROPIC_HEADERS_EXTRA}
    data = _post("https://api.anthropic.com/v1/messages", headers, payload, "anthropic")
    blocks = data.get("content") or []
    text = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
    usage = data.get("usage") or {}
    return Result(
        text=text,
        in_tokens=int(usage.get("input_tokens") or 0),
        out_tokens=int(usage.get("output_tokens") or 0),
    )


def list_anthropic(api_key: str) -> list[str]:
    headers = {"x-api-key": api_key, **ANTHROPIC_HEADERS_EXTRA}
    data = _get("https://api.anthropic.com/v1/models", headers, "anthropic")
    return sorted(str(m.get("id", "")) for m in data.get("data", []))


# --------------------------------------------------------------------------
# mock - API 키 없이 파이프라인 점검용
# --------------------------------------------------------------------------
def call_mock(model: str, api_key: str, system: str, user: str) -> Result:
    """입력에서 결정적으로(같은 입력 → 같은 출력) 가짜 결과를 만듭니다."""
    m = re.search(r"원본 상품명: (.+)", user)
    base = (m.group(1).strip() if m else "샘플상품")[:20]
    cat = re.search(r"카테고리: (.+)", user)
    brand = re.search(r"브랜드: (.+)", user)

    parts = [base]
    if brand:
        parts.append(brand.group(1).strip()[:10])
    if cat:
        # '주방용품 > 컵/텀블러' 처럼 경로로 오면 말단만 씁니다.
        leaf = cat.group(1).strip().split(">")[-1].strip()
        leaf = re.split(r"[/,]", leaf)[0].strip()
        if leaf:
            parts.append(leaf[:8])
    name = " ".join(parts)[:45]

    seed = hashlib.md5(user.encode()).hexdigest()[:6]
    desc = (
        f"{base} 상품입니다.\n\n"
        f"주요 특징\n"
        f"- 일상에서 쓰기 편한 크기와 무게입니다.\n"
        f"- 관리가 쉬워 오래 사용할 수 있습니다.\n"
        f"- 선물용 포장도 가능합니다.\n\n"
        f"추천 상황\n"
        f"집, 사무실, 야외 어디서든 활용할 수 있습니다. "
        f"처음 구매하시는 분께도 부담 없는 구성입니다.\n\n"
        f"배송 및 주의사항\n"
        f"평일 오후 2시 이전 주문은 당일 출고됩니다. "
        f"제품 특성상 모니터 환경에 따라 색상이 다르게 보일 수 있습니다. "
        f"수령 후 이상이 있으면 고객센터로 연락 주세요.\n\n"
        f"[mock 모드 출력 / 식별자 {seed}] "
        f"이 글은 실제 AI가 쓴 것이 아니라 동작 점검용 더미 텍스트입니다. "
        f"실제 운영에서는 --provider 를 gemini 등으로 바꿔 주세요."
    )
    tag_base = re.sub(r"\s+", "", base)[:6] or "샘플"
    tags = [f"{tag_base}{i}" for i in range(1, 11)]
    payload = {"product_name": name, "description": desc, "tags": tags}
    text = json.dumps(payload, ensure_ascii=False)
    return Result(text=text, in_tokens=len(user) // 4, out_tokens=len(text) // 4)


CALLERS = {
    "mock": call_mock,
    "gemini": call_gemini,
    "openai": call_openai,
    "anthropic": call_anthropic,
}

LISTERS = {
    "gemini": list_gemini,
    "openai": list_openai,
    "anthropic": list_anthropic,
}


def generate(provider: str, model: str, api_key: str, system: str, user: str) -> Result:
    fn = CALLERS.get(provider)
    if fn is None:
        raise ProviderError(f"알 수 없는 공급자: {provider}", retryable=False)
    return fn(model, api_key, system, user)
