"""설정 파일(config.yaml) 로드 및 검증."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

VALID_PROVIDERS = ("mock", "gemini", "openai", "anthropic")

ENV_KEY_NAMES = {
    "gemini": "GEMINI_API_KEY",
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
}


class ConfigError(Exception):
    """설정이 잘못됐을 때. 메시지는 사용자에게 그대로 보여줍니다."""


@dataclass
class RateLimit:
    rpm: int = 10
    workers: int = 2
    max_retries: int = 4


@dataclass
class Pricing:
    input_per_1m_usd: float = 0.0
    output_per_1m_usd: float = 0.0

    @property
    def enabled(self) -> bool:
        return self.input_per_1m_usd > 0 or self.output_per_1m_usd > 0

    def cost_usd(self, in_tokens: int, out_tokens: int) -> float:
        return (
            in_tokens / 1_000_000 * self.input_per_1m_usd
            + out_tokens / 1_000_000 * self.output_per_1m_usd
        )


@dataclass
class Config:
    provider: str = "mock"
    models: dict[str, str] = field(default_factory=dict)
    rate_limit: RateLimit = field(default_factory=RateLimit)
    max_chars: int = 50
    hard_max_chars: int = 100
    banned_phrases: list[str] = field(default_factory=list)
    allowed_special_chars: str = "()[]/+&,.-"
    tag_count: int = 10
    desc_min_chars: int = 300
    desc_max_chars: int = 1200
    columns: dict[str, str] = field(default_factory=dict)
    pricing: Pricing = field(default_factory=Pricing)

    @property
    def model(self) -> str:
        if self.provider == "mock":
            return "mock"
        model = self.models.get(self.provider)
        if not model:
            raise ConfigError(
                f"config.yaml 의 models 에 '{self.provider}' 모델 이름이 없습니다.\n"
                f"  models:\n    {self.provider}: <모델이름>\n"
                f"실제 사용 가능한 모델은 다음으로 확인하세요:\n"
                f"  python3 -m src.main --list-models --provider {self.provider}"
            )
        return model

    @property
    def api_key_env(self) -> str | None:
        return ENV_KEY_NAMES.get(self.provider)

    def api_key(self) -> str:
        """환경변수에서 API 키를 읽습니다. 없으면 친절한 오류."""
        env = self.api_key_env
        if env is None:
            return ""
        key = (os.environ.get(env) or "").strip()
        if not key:
            raise ConfigError(
                f"API 키가 없습니다. 환경변수 {env} 를 설정해야 합니다.\n\n"
                f"방법 1) .env 파일에 적기 (권장)\n"
                f"  cp .env.example .env\n"
                f"  그리고 .env 파일을 열어 {env}=발급받은키  로 채우세요.\n\n"
                f"방법 2) 터미널에서 바로 넣기\n"
                f"  export {env}='발급받은키'\n\n"
                f"키 없이 동작만 확인하려면:  --provider mock"
            )
        return key


def _require(d: dict[str, Any], key: str, default: Any) -> Any:
    v = d.get(key)
    return default if v is None else v


def load_config(path: str | Path = "config.yaml") -> Config:
    p = Path(path)
    if not p.exists():
        raise ConfigError(f"설정 파일을 찾을 수 없습니다: {p}")
    try:
        raw = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as e:
        raise ConfigError(f"config.yaml 형식이 잘못됐습니다 (들여쓰기 확인):\n{e}") from e
    if not isinstance(raw, dict):
        raise ConfigError("config.yaml 최상위는 key: value 형태여야 합니다.")

    rl = _require(raw, "rate_limit", {}) or {}
    pn = _require(raw, "product_name", {}) or {}
    tg = _require(raw, "tags", {}) or {}
    de = _require(raw, "description", {}) or {}
    pr = _require(raw, "pricing", {}) or {}

    cfg = Config(
        provider=str(_require(raw, "provider", "mock")).strip().lower(),
        models=dict(_require(raw, "models", {}) or {}),
        rate_limit=RateLimit(
            rpm=int(_require(rl, "rpm", 10)),
            workers=int(_require(rl, "workers", 2)),
            max_retries=int(_require(rl, "max_retries", 4)),
        ),
        max_chars=int(_require(pn, "max_chars", 50)),
        hard_max_chars=int(_require(pn, "hard_max_chars", 100)),
        banned_phrases=[str(x) for x in (_require(raw, "banned_phrases", []) or [])],
        allowed_special_chars=str(_require(raw, "allowed_special_chars", "()[]/+&,.-")),
        tag_count=int(_require(tg, "count", 10)),
        desc_min_chars=int(_require(de, "min_chars", 300)),
        desc_max_chars=int(_require(de, "max_chars", 1200)),
        columns=dict(_require(raw, "columns", {}) or {}),
        pricing=Pricing(
            input_per_1m_usd=float(_require(pr, "input_per_1m_usd", 0) or 0),
            output_per_1m_usd=float(_require(pr, "output_per_1m_usd", 0) or 0),
        ),
    )

    if cfg.provider not in VALID_PROVIDERS:
        raise ConfigError(
            f"provider 값이 잘못됐습니다: '{cfg.provider}'\n"
            f"가능한 값: {', '.join(VALID_PROVIDERS)}"
        )
    if cfg.rate_limit.rpm < 1:
        raise ConfigError("rate_limit.rpm 은 1 이상이어야 합니다.")
    if cfg.rate_limit.workers < 1:
        raise ConfigError("rate_limit.workers 는 1 이상이어야 합니다.")
    if not cfg.columns.get("raw_name"):
        raise ConfigError("config.yaml 의 columns.raw_name 은 반드시 있어야 합니다.")
    if cfg.max_chars > cfg.hard_max_chars:
        raise ConfigError("product_name.max_chars 가 hard_max_chars 보다 클 수 없습니다.")
    return cfg
