"""배치 실행: 속도 제한, 재시도, 중단 후 재개(체크포인트)."""
from __future__ import annotations

import hashlib
import json
import random
import re
import sys
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .config import Config
from .prompts import SYSTEM_PROMPT, build_user_prompt
from .providers import ProviderError, generate
from .validate import validate

CODE_FENCE = re.compile(r"^\s*```(?:json)?\s*|\s*```\s*$", re.IGNORECASE)


class RateLimiter:
    """분당 최대 n회로 제한하는 슬라이딩 윈도우. 여러 스레드에서 안전."""

    def __init__(self, rpm: int):
        self.rpm = max(1, rpm)
        self._hits: deque[float] = deque()
        self._lock = threading.Lock()

    def acquire(self) -> None:
        while True:
            with self._lock:
                now = time.monotonic()
                while self._hits and now - self._hits[0] >= 60.0:
                    self._hits.popleft()
                if len(self._hits) < self.rpm:
                    self._hits.append(now)
                    return
                wait = 60.0 - (now - self._hits[0]) + 0.05
            time.sleep(max(0.05, wait))


def extract_json(text: str) -> dict[str, Any]:
    """AI 응답에서 JSON 객체를 꺼냅니다. 코드블록으로 감싸져 와도 처리."""
    if not text or not text.strip():
        raise ValueError("응답이 비어 있습니다")
    cleaned = CODE_FENCE.sub("", text.strip())
    try:
        obj = json.loads(cleaned)
    except json.JSONDecodeError:
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start == -1 or end <= start:
            raise ValueError(f"JSON을 찾을 수 없습니다: {text[:200]}") from None
        try:
            obj = json.loads(cleaned[start : end + 1])
        except json.JSONDecodeError as e:
            raise ValueError(f"JSON 파싱 실패: {e}. 원문: {text[:200]}") from e
    if not isinstance(obj, dict):
        raise ValueError(f"JSON 최상위가 객체가 아닙니다: {type(obj).__name__}")
    return obj


def normalize_output(obj: dict[str, Any]) -> tuple[str, str, list[str]]:
    """키 이름이 조금 달라도 받아들이고, 태그를 리스트로 정규화."""
    name = obj.get("product_name") or obj.get("상품명") or obj.get("name") or ""
    desc = obj.get("description") or obj.get("상세설명") or obj.get("desc") or ""
    raw_tags = obj.get("tags") or obj.get("태그") or obj.get("keywords") or []
    if isinstance(raw_tags, str):
        raw_tags = [t for t in re.split(r"[,\n]", raw_tags)]
    tags = [str(t).strip().lstrip("#") for t in raw_tags if str(t).strip()]
    return str(name).strip(), str(desc).strip(), tags


@dataclass
class Stats:
    done: int = 0
    failed: int = 0
    skipped: int = 0
    warned: int = 0
    in_tokens: int = 0
    out_tokens: int = 0
    lock: threading.Lock = field(default_factory=threading.Lock)


def row_key(index: int, item: dict[str, str]) -> str:
    """입력이 바뀌면 캐시가 무효화되도록 내용 해시를 포함."""
    blob = json.dumps(item, ensure_ascii=False, sort_keys=True)
    return f"{index}:{hashlib.md5(blob.encode()).hexdigest()[:10]}"


def load_checkpoint(path: Path) -> dict[str, dict[str, Any]]:
    if not path.exists():
        return {}
    out: dict[str, dict[str, Any]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue          # 손상된 줄은 무시하고 계속
        key = rec.get("_key")
        if key:
            out[key] = rec
    return out


def run_batch(
    cfg: Config,
    items: list[dict[str, str]],
    api_key: str,
    checkpoint_path: Path,
    log: Callable[[str], None] = lambda m: print(m, file=sys.stderr),
) -> tuple[list[dict[str, Any]], Stats]:
    """items 를 처리해 결과 레코드 목록과 통계를 반환합니다."""
    limiter = RateLimiter(cfg.rate_limit.rpm)
    stats = Stats()
    cache = load_checkpoint(checkpoint_path)
    if cache:
        log(f"  이전 작업 {len(cache)}건을 이어받습니다 (체크포인트: {checkpoint_path.name})")

    results: list[dict[str, Any] | None] = [None] * len(items)
    ck_lock = threading.Lock()
    ck_file = checkpoint_path.open("a", encoding="utf-8")
    total = len(items)

    def append_checkpoint(rec: dict[str, Any]) -> None:
        with ck_lock:
            ck_file.write(json.dumps(rec, ensure_ascii=False) + "\n")
            ck_file.flush()

    def work(idx: int, item: dict[str, str]) -> None:
        key = row_key(idx, item)
        if key in cache:
            results[idx] = cache[key]
            with stats.lock:
                stats.skipped += 1
                stats.done += 1
            return

        user = build_user_prompt(cfg, item)
        last_err = ""
        for attempt in range(1, cfg.rate_limit.max_retries + 1):
            try:
                limiter.acquire()
                res = generate(cfg.provider, cfg.model, api_key, SYSTEM_PROMPT, user)
                name, desc, tags = normalize_output(extract_json(res.text))
                warns = validate(cfg, name, desc, tags)
                rec = {
                    "_key": key,
                    "_index": idx,
                    "상태": "성공",
                    "생성_상품명": name,
                    "상품명_글자수": len(name),
                    "생성_상세설명": desc,
                    "생성_태그": ", ".join(tags),
                    "경고": " | ".join(warns),
                    "오류": "",
                    "_in": res.in_tokens,
                    "_out": res.out_tokens,
                }
                results[idx] = rec
                append_checkpoint(rec)
                with stats.lock:
                    stats.done += 1
                    stats.in_tokens += res.in_tokens
                    stats.out_tokens += res.out_tokens
                    if warns:
                        stats.warned += 1
                    n = stats.done
                if n % 5 == 0 or n == total:
                    log(f"  진행 {n}/{total}")
                return

            except ProviderError as e:
                last_err = str(e)
                if not e.retryable or attempt == cfg.rate_limit.max_retries:
                    break
                backoff = min(60.0, 2.0 ** attempt) + random.uniform(0, 1.0)
                log(f"  [{idx + 1}행] 재시도 {attempt}/{cfg.rate_limit.max_retries} "
                    f"({backoff:.1f}초 후): {str(e)[:120]}")
                time.sleep(backoff)
            except (ValueError, KeyError, TypeError) as e:
                # 응답 형식 오류 - 한 번 더 시도해 볼 가치가 있음
                last_err = f"응답 해석 실패: {e}"
                if attempt == cfg.rate_limit.max_retries:
                    break
                time.sleep(1.0 + attempt)

        rec = {
            "_key": key,
            "_index": idx,
            "상태": "실패",
            "생성_상품명": "",
            "상품명_글자수": 0,
            "생성_상세설명": "",
            "생성_태그": "",
            "경고": "",
            "오류": last_err[:500],
            "_in": 0,
            "_out": 0,
        }
        results[idx] = rec
        append_checkpoint(rec)
        with stats.lock:
            stats.failed += 1
            stats.done += 1
        log(f"  [{idx + 1}행] 실패: {last_err[:160]}")

    try:
        with ThreadPoolExecutor(max_workers=cfg.rate_limit.workers) as pool:
            list(pool.map(lambda p: work(*p), list(enumerate(items))))
    finally:
        ck_file.close()

    # 체크포인트에서 복원한 레코드의 토큰도 합산
    for r in results:
        if r and r.get("상태") == "성공" and r.get("_key") in cache:
            stats.in_tokens += int(r.get("_in") or 0)
            stats.out_tokens += int(r.get("_out") or 0)
            if r.get("경고"):
                stats.warned += 1

    return [r for r in results if r is not None], stats
