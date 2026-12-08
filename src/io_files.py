"""CSV / XLSX 읽기·쓰기.

한국 엑셀이 저장한 CSV는 인코딩이 utf-8-sig 또는 cp949(euc-kr)인 경우가 많아
여러 인코딩을 순서대로 시도합니다.
"""
from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from openpyxl import Workbook, load_workbook

# 한국 환경에서 흔한 순서
CSV_ENCODINGS = ("utf-8-sig", "utf-8", "cp949", "euc-kr")


class FileError(Exception):
    """파일을 읽거나 쓸 수 없을 때. 메시지를 사용자에게 그대로 보여줍니다."""


def _norm(s: Any) -> str:
    """셀 값을 문자열로. None 은 빈 문자열."""
    if s is None:
        return ""
    return str(s).strip()


def read_rows(path: str | Path) -> tuple[list[str], list[dict[str, str]]]:
    """표를 읽어 (열이름 목록, 행 딕셔너리 목록) 으로 반환."""
    p = Path(path)
    if not p.exists():
        raise FileError(f"입력 파일이 없습니다: {p}")
    if p.suffix.lower() in (".xlsx", ".xlsm"):
        return _read_xlsx(p)
    if p.suffix.lower() in (".csv", ".txt", ".tsv"):
        return _read_csv(p)
    raise FileError(
        f"지원하지 않는 파일 형식입니다: {p.suffix}\n"
        f"지원 형식: .csv .xlsx\n"
        f"엑셀에서 '다른 이름으로 저장' → CSV UTF-8 또는 통합 문서(.xlsx) 로 저장하세요."
    )


def _read_csv(p: Path) -> tuple[list[str], list[dict[str, str]]]:
    raw = p.read_bytes()
    if not raw.strip():
        raise FileError(f"파일이 비어 있습니다: {p}")

    text = None
    used = None
    for enc in CSV_ENCODINGS:
        try:
            text = raw.decode(enc)
            used = enc
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        raise FileError(
            f"CSV 인코딩을 알 수 없습니다: {p}\n"
            f"엑셀에서 '다른 이름으로 저장' → 'CSV UTF-8(쉼표로 분리)' 로 다시 저장해 주세요."
        )

    delimiter = "\t" if p.suffix.lower() == ".tsv" else ","
    reader = csv.DictReader(text.splitlines(), delimiter=delimiter)
    if not reader.fieldnames:
        raise FileError(f"첫 줄(열 이름)을 읽을 수 없습니다: {p}")

    headers = [_norm(h) for h in reader.fieldnames]
    rows: list[dict[str, str]] = []
    for r in reader:
        rows.append({_norm(k): _norm(v) for k, v in r.items() if k is not None})
    if not rows:
        raise FileError(f"데이터 행이 없습니다(열 이름 줄만 있음): {p}")
    _ = used  # 디버깅용으로 남겨둠
    return headers, rows


def _read_xlsx(p: Path) -> tuple[list[str], list[dict[str, str]]]:
    try:
        wb = load_workbook(p, read_only=True, data_only=True)
    except Exception as e:
        raise FileError(f"엑셀 파일을 열 수 없습니다: {p}\n{e}") from e
    try:
        ws = wb.active
        if ws is None:
            raise FileError(f"시트를 찾을 수 없습니다: {p}")
        it = ws.iter_rows(values_only=True)
        try:
            header_row = next(it)
        except StopIteration:
            raise FileError(f"파일이 비어 있습니다: {p}") from None
        headers = [_norm(h) for h in header_row]
        # 뒤쪽 빈 열 제거
        while headers and headers[-1] == "":
            headers.pop()
        if not any(headers):
            raise FileError(f"첫 줄(열 이름)이 비어 있습니다: {p}")

        rows: list[dict[str, str]] = []
        for raw_row in it:
            vals = [_norm(v) for v in raw_row[: len(headers)]]
            vals += [""] * (len(headers) - len(vals))
            if not any(vals):          # 완전히 빈 줄은 건너뜀
                continue
            rows.append(dict(zip(headers, vals)))
        if not rows:
            raise FileError(f"데이터 행이 없습니다(열 이름 줄만 있음): {p}")
        return headers, rows
    finally:
        wb.close()


def write_rows(
    path: str | Path, headers: list[str], rows: list[dict[str, Any]]
) -> None:
    """결과를 CSV 또는 XLSX 로 저장. 상위 폴더가 없으면 만듭니다."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    suffix = p.suffix.lower()
    if suffix == ".xlsx":
        _write_xlsx(p, headers, rows)
    elif suffix in (".csv", ""):
        if suffix == "":
            p = p.with_suffix(".csv")
        _write_csv(p, headers, rows)
    else:
        raise FileError(f"출력은 .csv 또는 .xlsx 만 지원합니다: {p.suffix}")


def _write_csv(p: Path, headers: list[str], rows: list[dict[str, Any]]) -> None:
    # utf-8-sig: 엑셀에서 바로 열어도 한글이 깨지지 않습니다.
    with p.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=headers, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({h: r.get(h, "") for h in headers})


def _write_xlsx(p: Path, headers: list[str], rows: list[dict[str, Any]]) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "결과"
    ws.append(headers)
    for r in rows:
        ws.append([r.get(h, "") for h in headers])
    # 열 너비를 대충 맞춰 읽기 편하게
    widths = {1: 30, 2: 45, 3: 60, 4: 35}
    for idx, width in widths.items():
        if idx <= len(headers):
            ws.column_dimensions[ws.cell(row=1, column=idx).column_letter].width = width
    wb.save(p)
