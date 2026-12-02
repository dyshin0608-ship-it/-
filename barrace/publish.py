"""Thumbnail and upload copy for a race episode.

Both are built from the same loaded series as the video, so the card shows the
real finishing order and the description quotes real figures. Korean copy sits
beside the English: the video needs no dubbing, so a second language costs only
this text.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PIL import Image, ImageDraw

from visrace import theme
from visrace.overlays import wrap
from visrace.render import fit

from .data import Series, compact, ko_name, load, particle, ranking
from .render import BAR_HUE

W, H = 1280, 720
PAD = 58


def thumbnail(series: Series, headline: str, rows: int = 5,
              kicker: str = "") -> Image.Image:
    im = Image.new("RGB", (W, H), theme.SURFACE)
    d = ImageDraw.Draw(im)
    left_w = round(W * 0.46) - PAD
    right_x = round(W * 0.46) + 8
    right_w = W - right_x - PAD

    d.rounded_rectangle([PAD, PAD, PAD + 110, PAD + 9], radius=4,
                        fill=theme.FINISHED)

    size = 104
    while size > 42:
        font = theme.display(size)
        lines = wrap(d, headline, font, left_w)
        if len(lines) <= 4 and all(d.textlength(x, font=font) <= left_w
                                   for x in lines):
            break
        size -= 4
    y = max(PAD + 50, (H - len(lines) * round(size * 1.05)) // 2 - 16)
    for line in lines:
        d.text((PAD, y), line, font=font, fill=theme.TEXT_PRIMARY)
        y += round(size * 1.05)

    if kicker:
        kf = fit(d, kicker, left_w, theme.mono_regular, 24, floor=13)
        d.text((PAD, H - PAD - 26), kicker, font=kf, fill=theme.TEXT_SECONDARY)

    final = ranking(series.at(len(series.years) - 1), rows)
    peak = final[0][1] if final else 1.0
    row_h = (H - PAD * 2) // rows
    bar_h = round(row_h * 0.58)
    name_f = theme.semibold(27)
    val_f = theme.mono(24)
    for i, (code, value) in enumerate(final):
        top = PAD + i * row_h
        d.text((right_x, top), series.names[code][:18], font=name_f,
               fill=theme.TEXT_PRIMARY)
        bar_y = top + 36
        bw = max(6, int(right_w * (value / peak)))
        d.rounded_rectangle([right_x, bar_y, right_x + bw, bar_y + bar_h],
                            radius=5, fill=theme.FINISHED if i == 0 else BAR_HUE)
        lab = compact(value)
        lw = d.textlength(lab, font=val_f)
        if bw > lw + 24:
            d.text((right_x + bw - lw - 12, bar_y + (bar_h - 24) / 2), lab,
                   font=val_f, fill=theme.SURFACE)
        else:
            d.text((right_x + bw + 10, bar_y + (bar_h - 24) / 2), lab,
                   font=val_f, fill=theme.TEXT_SECONDARY)
    return im


def copy_for(series: Series, lang: str = "en", rows: int = 12) -> str:
    span = len(series.years) - 1
    first = ranking(series.at(0), 3)
    last = ranking(series.at(span), 5)
    y0, y1 = series.years[0], series.years[-1]
    lead_then = series.names[first[0][0]]
    lead_now = series.names[last[0][0]]

    if lang == "ko":
        then_ko = ko_name(first[0][0], lead_then)
        now_ko = ko_name(last[0][0], lead_now)
        to_particle = particle(now_ko, "으로", "로")
        was_particle = particle(then_ko, "이었고", "였고")
        titles = [
            f"나라별 인구 순위 {y0}~{y1} — {then_ko}에서 {now_ko}{to_particle}",
            f"{y1 - y0}년간 인구 1위는 어떻게 바뀌었나",
            f"세계 인구 순위 변화 {y0}~{y1}",
        ]
        body = [
            f"{y0}년부터 {y1}년까지 {y1 - y0}년간, 인구 상위 {rows}개국의 순위가 "
            f"어떻게 바뀌었는지 보여줍니다. {y0}년 1위는 {then_ko}{was_particle} "
            f"{y1}년 1위는 {now_ko}입니다.",
            "",
            f"{y1}년 상위 5개국:",
        ]
        body += [f"  {i}. {ko_name(c, series.names[c])} ({series.names[c]}) {compact(v)}"
                 for i, (c, v) in enumerate(last, 1)]
        body += [
            "",
            "막대 하나가 나라 하나이고, 길수록 인구가 많습니다. 연도는 오른쪽 "
            "위에 있습니다. 순위가 올라갈 때마다 소리가 납니다.",
            "",
            f"출처: {series.source}, 지표 {series.indicator}. 모든 수치는 공개 "
            "데이터를 그대로 사용했고, 화면과 소리 전부 이 채널을 위해 작성한 "
            "코드로 생성했습니다. 스톡 영상·음원, 생성형 AI 영상·음성을 "
            "사용하지 않았습니다.",
            "",
            "#인구 #통계 #데이터시각화 #세계인구 #순위",
        ]
    else:
        titles = [
            f"Population by Country {y0}–{y1} — {lead_then} to {lead_now}",
            f"How the World's Most Populous Country Changed, {y0}–{y1}",
            f"World Population Ranking {y0}–{y1}",
        ]
        body = [
            f"{y1 - y0} years of population rankings for the top {rows} countries. "
            f"In {y0} the largest was {lead_then}; by {y1} it is {lead_now}.",
            "",
            f"Top five in {y1}:",
        ]
        body += [f"  {i}. {series.names[c]} {compact(v)}"
                 for i, (c, v) in enumerate(last, 1)]
        body += [
            "",
            "Each bar is a country, longer meaning more people. The year is in "
            "the top right. A note sounds whenever a country moves up a place.",
            "",
            f"Source: {series.source}, indicator {series.indicator}. Every figure "
            "is the published value, unaltered. Everything on screen and in the "
            "audio is rendered from original code written for this channel: no "
            "stock footage, no stock music, no generative-AI footage or voice.",
            "",
            "#population #data #dataviz #worldpopulation #statistics",
        ]

    head = "제목 후보" if lang == "ko" else "TITLE OPTIONS"
    out = [f"[{lang}] {head}", "-" * 40]
    out += [f"{i}. {t}   ({len(t)} chars)" for i, t in enumerate(titles, 1)]
    out += ["", "설명" if lang == "ko" else "DESCRIPTION", "-" * 40]
    out += body
    return "\n".join(out)


def main(argv=None):
    p = argparse.ArgumentParser(prog="barrace.publish")
    p.add_argument("--data", default="")
    p.add_argument("--headline", default="WHO HAS THE MOST PEOPLE?")
    p.add_argument("--kicker", default="1960-2024  |  World Bank Open Data")
    p.add_argument("--outdir", default="out/race")
    args = p.parse_args(argv)

    series = load(args.data) if args.data else load()
    out = Path(args.outdir)
    out.mkdir(parents=True, exist_ok=True)
    thumbnail(series, args.headline, kicker=args.kicker).save(out / "thumb.png")
    for lang in ("en", "ko"):
        name = "copy.txt" if lang == "en" else "copy.ko.txt"
        (out / name).write_text(copy_for(series, lang), encoding="utf-8")
    print(f"wrote {out}/thumb.png, copy.txt, copy.ko.txt")


if __name__ == "__main__":
    main()
