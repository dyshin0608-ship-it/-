"""명령줄 입구.

사용 예:
  python3 -m src.main --input samples/입력_샘플.csv --output out/결과.xlsx
  python3 -m src.main -i 내상품.xlsx -o out/결과.csv --provider gemini --limit 5
  python3 -m src.main --list-models --provider gemini
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from dotenv import load_dotenv

from .config import VALID_PROVIDERS, Config, ConfigError, load_config
from .io_files import FileError, read_rows, write_rows
from .providers import LISTERS, ProviderError
from .runner import run_batch

OUT_HEADERS = [
    "원본상품명",
    "생성_상품명",
    "상품명_글자수",
    "생성_태그",
    "경고",
    "상태",
    "오류",
    "생성_상세설명",
]


def log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="python3 -m src.main",
        description="상품 목록(CSV/엑셀)을 받아 상품명·상세설명·태그를 일괄 생성합니다.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("-i", "--input", help="입력 파일 (.csv 또는 .xlsx)")
    p.add_argument("-o", "--output", default="out/결과.xlsx", help="출력 파일 (기본: out/결과.xlsx)")
    p.add_argument("-c", "--config", default="config.yaml", help="설정 파일 (기본: config.yaml)")
    p.add_argument("--provider", help="config.yaml 설정을 무시하고 공급자 지정 (mock/gemini/openai/anthropic)")
    p.add_argument("--model", help="config.yaml 설정을 무시하고 모델 지정")
    p.add_argument("--limit", type=int, help="앞에서 N개만 처리 (요금 테스트용)")
    p.add_argument("--rpm", type=int, help="분당 요청 수 덮어쓰기")
    p.add_argument("--list-models", action="store_true", help="사용 가능한 모델 목록만 출력하고 종료")
    p.add_argument("--fresh", action="store_true", help="이전 체크포인트를 무시하고 처음부터")
    p.add_argument("-y", "--yes", action="store_true", help="확인 질문 없이 바로 실행")
    return p


def apply_overrides(cfg: Config, args: argparse.Namespace) -> Config:
    """명령줄 인자로 설정을 덮어씁니다. 덮어쓴 값도 다시 검증합니다."""
    if args.provider:
        want = args.provider.strip().lower()
        if want not in VALID_PROVIDERS:
            raise ConfigError(
                f"--provider 값이 잘못됐습니다: '{args.provider}'\n"
                f"가능한 값: {', '.join(VALID_PROVIDERS)}\n"
                f"(Claude 를 쓰려면 --provider anthropic 입니다)"
            )
        cfg.provider = want
    if args.model:
        cfg.models[cfg.provider] = args.model
    if args.rpm is not None:
        if args.rpm < 1:
            raise ConfigError("--rpm 은 1 이상이어야 합니다.")
        cfg.rate_limit.rpm = args.rpm
    if args.limit is not None and args.limit < 1:
        raise ConfigError("--limit 은 1 이상이어야 합니다.")
    return cfg


def do_list_models(cfg: Config) -> int:
    lister = LISTERS.get(cfg.provider)
    if lister is None:
        log(f"'{cfg.provider}' 는 모델 목록 조회를 지원하지 않습니다. "
            f"가능: {', '.join(LISTERS)}")
        return 2
    key = cfg.api_key()
    log(f"[{cfg.provider}] 모델 목록 조회 중...")
    names = lister(key)
    if not names:
        log("조회된 모델이 없습니다.")
        return 1
    print(f"\n[{cfg.provider}] 사용 가능한 모델 {len(names)}개:\n")
    for n in names:
        print(f"  {n}")
    print(f"\n→ config.yaml 의  models.{cfg.provider}  에 원하는 이름을 넣으세요.\n")
    return 0


def map_items(cfg: Config, headers: list[str], rows: list[dict[str, str]]) -> list[dict[str, str]]:
    """엑셀 열 이름을 내부 이름으로 변환하고, 필수 열을 검사합니다."""
    name_col = cfg.columns["raw_name"]
    if name_col not in headers:
        raise FileError(
            f"입력 파일에 '{name_col}' 열이 없습니다.\n"
            f"파일의 열 이름: {', '.join(h for h in headers if h) or '(없음)'}\n\n"
            f"해결: config.yaml 의 columns.raw_name 값을 실제 열 이름으로 바꾸세요."
        )
    present = {k: v for k, v in cfg.columns.items() if v in headers}
    missing = [f"{k}({v})" for k, v in cfg.columns.items() if v not in headers]
    if missing:
        log(f"  참고: 선택 열이 없어 건너뜁니다 - {', '.join(missing)}")

    items: list[dict[str, str]] = []
    skipped_blank = 0
    for r in rows:
        item = {key: (r.get(col) or "").strip() for key, col in present.items()}
        if not item.get("raw_name"):
            skipped_blank += 1
            continue
        items.append(item)
    if skipped_blank:
        log(f"  '{name_col}' 이 빈 행 {skipped_blank}개를 건너뜁니다")
    if not items:
        raise FileError(f"처리할 행이 없습니다. '{name_col}' 열이 모두 비어 있습니다.")
    return items


def confirm(cfg: Config, count: int, auto_yes: bool) -> bool:
    print("\n" + "=" * 58)
    print("  실행 내용 확인")
    print("=" * 58)
    print(f"  공급자   : {cfg.provider}")
    print(f"  모델     : {cfg.model}")
    print(f"  처리 건수 : {count}건")
    print(f"  분당 제한 : {cfg.rate_limit.rpm}회 / 동시 {cfg.rate_limit.workers}개")
    est_min = count / max(1, cfg.rate_limit.rpm)
    print(f"  예상 시간 : 약 {est_min:.1f}분 (재시도 없을 때)")
    if cfg.provider == "mock":
        print("\n  ※ mock 모드입니다. API를 호출하지 않고 가짜 결과를 만듭니다. 요금 0원.")
    else:
        print("\n  ※ 실제 API를 호출합니다. 요금이 발생할 수 있습니다.")
        if cfg.provider == "gemini":
            print("  ※ 경고: Gemini 무료 등급은 입력 내용을 구글의 제품 개선에 사용합니다.")
            print("     고객사 자료를 처리할 때는 유료 등급을 쓰세요.")
        print(f"  ※ 먼저 적은 수로 시험하세요:  --limit 3")
    print("=" * 58)
    if auto_yes or cfg.provider == "mock":
        return True
    if not sys.stdin.isatty():
        log("확인 입력을 받을 수 없습니다. 자동 실행하려면 --yes 를 붙이세요.")
        return False
    try:
        ans = input("  진행할까요? [y/N] ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        return False
    return ans in ("y", "yes")


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    args = build_parser().parse_args(argv)

    try:
        cfg = apply_overrides(load_config(args.config), args)
    except ConfigError as e:
        log(f"\n[설정 오류]\n{e}\n")
        return 2

    if args.list_models:
        try:
            return do_list_models(cfg)
        except (ConfigError, ProviderError) as e:
            log(f"\n[오류]\n{e}\n")
            return 1

    if not args.input:
        log("\n입력 파일이 필요합니다.  예:  --input samples/입력_샘플.csv")
        log("도움말:  python3 -m src.main --help\n")
        return 2

    try:
        headers, rows = read_rows(args.input)
        log(f"  입력 읽기 완료: {len(rows)}행")
        items = map_items(cfg, headers, rows)
        if args.limit:
            items = items[: args.limit]
            log(f"  --limit 적용: 앞 {len(items)}건만 처리")
        api_key = cfg.api_key()
    except (FileError, ConfigError) as e:
        log(f"\n[오류]\n{e}\n")
        return 2

    if not confirm(cfg, len(items), args.yes):
        log("취소했습니다.")
        return 1

    out_path = Path(args.output)
    ck_path = out_path.with_suffix("").with_name(out_path.stem + ".checkpoint.jsonl")
    ck_path.parent.mkdir(parents=True, exist_ok=True)
    if args.fresh and ck_path.exists():
        ck_path.unlink()
        log("  --fresh: 이전 체크포인트를 삭제했습니다")

    log("\n생성을 시작합니다...")
    try:
        records, stats = run_batch(cfg, items, api_key, ck_path, log)
    except KeyboardInterrupt:
        log("\n중단했습니다. 다시 같은 명령을 실행하면 이어서 진행합니다.")
        return 130

    out_rows = []
    for rec in sorted(records, key=lambda r: r.get("_index", 0)):
        idx = rec.get("_index", 0)
        raw = items[idx].get("raw_name", "") if idx < len(items) else ""
        out_rows.append({"원본상품명": raw, **{k: rec.get(k, "") for k in OUT_HEADERS[1:]}})

    try:
        write_rows(out_path, OUT_HEADERS, out_rows)
    except FileError as e:
        log(f"\n[저장 오류]\n{e}\n")
        return 2

    print("\n" + "=" * 58)
    print("  완료")
    print("=" * 58)
    print(f"  성공 {stats.done - stats.failed}건 / 실패 {stats.failed}건"
          + (f" / 재사용 {stats.skipped}건" if stats.skipped else ""))
    print(f"  확인 필요(경고 있음): {stats.warned}건")
    print(f"  토큰: 입력 {stats.in_tokens:,} / 출력 {stats.out_tokens:,}")
    if cfg.pricing.enabled:
        cost = cfg.pricing.cost_usd(stats.in_tokens, stats.out_tokens)
        print(f"  추정 비용: ${cost:.4f}")
    elif cfg.provider != "mock":
        print("  비용: config.yaml 의 pricing 에 단가를 넣으면 계산됩니다")
    print(f"\n  결과 파일: {out_path.resolve()}")
    if stats.warned:
        print(f"  → '경고' 열이 비어 있지 않은 {stats.warned}건만 사람이 확인하세요.")
    print("  → 업로드 전 스마트스토어센터 '상품명 검색품질 체크'로 검증하세요.")
    print("=" * 58 + "\n")
    return 0 if stats.failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
