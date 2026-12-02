"""Thumbnail and upload copy for a race episode.

Both are built from the same loaded series as the video, so the card shows the
real finishing order and the description quotes real figures. Korean copy sits
beside the English: the video needs no dubbing, so a second language costs only
this text.
"""

from __future__ import annotations

import re

import argparse
import sys
from pathlib import Path

from PIL import Image, ImageDraw

from visrace import theme

from . import flags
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
        fw = flags.paste(im, series.iso2.get(code, ""), right_x, top + 13, 26)
        d.text((right_x + (fw + 10 if fw else 0), top),
               series.names[code][:18], font=name_f, fill=theme.TEXT_PRIMARY)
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


#: Korean names for each indicator. The copy was written for population and
#: hardcoded the word, so every other episode came out as "나라별 인구 순위"
#: over GDP or fertility data.
KO_INDICATORS = {
    "SP.POP.TOTL": ("인구", "명"),
    "NY.GDP.MKTP.CD": ("GDP", "미국 달러"),
    "NY.GDP.PCAP.CD": ("1인당 GDP", "미국 달러"),
    "SP.DYN.LE00.IN": ("기대수명", "세"),
    "SP.URB.TOTL": ("도시 인구", "명"),
    "IT.NET.USER.ZS": ("인터넷 보급률", "인구 대비 %"),
    "MS.MIL.XPND.CD": ("국방비", "미국 달러"),
    "SP.DYN.TFRT.IN": ("합계출산율", "여성 1명당 출생아 수"),
    "SP.POP.65UP.TO.ZS": ("65세 이상 인구 비율", "인구 대비 %"),
    "EN.GHG.CO2.MT.CE.AR5": ("이산화탄소 배출량", "백만 톤"),
}


def plain_name(name: str) -> str:
    """'Fertility rate (births per woman)' -> 'Fertility rate'.

    The indicator name carries its unit in brackets, which reads as a mistake
    inside a title: "Fertility rate (births per woman) by Country".
    """
    return re.sub(r"\s*\([^)]*\)", "", name).strip()


def ko_indicator(series: Series) -> tuple[str, str]:
    name, unit = KO_INDICATORS.get(series.indicator, (None, None))
    return name or series.indicator_name, unit or series.unit


def copy_for(series: Series, lang: str = "en", rows: int = 12) -> str:
    span = len(series.years) - 1
    first = ranking(series.at(0), 1)
    last = ranking(series.at(span), 5)
    y0, y1 = series.years[0], series.years[-1]
    then_code, now_code = first[0][0], last[0][0]
    changed = then_code != now_code

    if lang == "ko":
        label, unit = ko_indicator(series)
        then = ko_name(then_code, series.names[then_code])
        now = ko_name(now_code, series.names[now_code])
        if changed:
            to_p = particle(now, "으로", "로")
            titles = [
                f"나라별 {label} 순위 {y0}~{y1} — {then}에서 {now}{to_p}",
                f"{span}년간 {label} 1위는 어떻게 바뀌었나",
                f"세계 {label} 순위 변화 {y0}~{y1}",
            ]
            opening = (f"{y0}년 1위는 {then}{particle(then, '이었고', '였고')} "
                       f"{y1}년 1위는 {now}입니다.")
        else:
            titles = [
                f"나라별 {label} 순위 {y0}~{y1} — {now}, {span}년 내내 1위",
                f"{span}년간 {label} 순위는 어떻게 바뀌었나",
                f"세계 {label} 순위 변화 {y0}~{y1}",
            ]
            opening = (f"{now}{particle(now, '은', '는')} {y0}년에도 {y1}년에도 "
                       f"1위입니다. 바뀐 것은 그 아래 순위입니다.")
        body = [
            f"{y0}년부터 {y1}년까지 {span}년간, {label} 상위 {rows}개국의 순위가 "
            f"어떻게 바뀌었는지 보여줍니다. {opening}",
            "",
            f"{y1}년 상위 5개국 (단위: {unit}):",
        ]
        body += [f"  {i}. {ko_name(c, series.names[c])} ({series.names[c]}) "
                 f"{compact(v)}" for i, (c, v) in enumerate(last, 1)]
        body += [
            "",
            f"막대 하나가 나라 하나이고, 길수록 {label}이 높습니다. 연도는 "
            "오른쪽 위에 있습니다. 순위가 올라갈 때마다 소리가 납니다.",
            "",
            f"출처: {series.source}, 지표 {series.indicator}. 모든 수치는 공개 "
            "데이터를 그대로 사용했고, 화면과 소리 전부 이 채널을 위해 작성한 "
            "코드로 생성했습니다. 스톡 영상·음원, 생성형 AI 영상·음성을 "
            "사용하지 않았습니다.",
            "",
            f"#{label.replace(' ', '')} #데이터시각화 #통계 #순위 #세계",
        ]
    else:
        label = plain_name(series.indicator_name)
        then, now = series.names[then_code], series.names[now_code]
        if changed:
            titles = [
                f"{label} by Country {y0}–{y1} \u2014 {then} to {now}",
                f"How the {label} Ranking Changed, {y0}–{y1}",
                f"World {label} Ranking {y0}–{y1}",
            ]
            opening = f"In {y0} the highest was {then}; by {y1} it is {now}."
        else:
            titles = [
                f"{label} by Country {y0}–{y1} \u2014 {now} Never Lost",
                f"How the {label} Ranking Changed, {y0}–{y1}",
                f"World {label} Ranking {y0}–{y1}",
            ]
            opening = (f"{now} was highest in {y0} and is still highest in "
                       f"{y1}. What changed is everything below it.")
        body = [
            f"{span} years of {label.lower()} rankings for the top {rows} "
            f"countries. {opening}",
            "",
            f"Top five in {y1}" + (f" ({series.unit})" if series.unit else "") + ":",
        ]
        body += [f"  {i}. {series.names[c]} {compact(v)}"
                 for i, (c, v) in enumerate(last, 1)]
        body += [
            "",
            f"Each bar is a country, longer meaning higher {label.lower()}. The "
            "year is in the top right. A note sounds whenever a country moves "
            "up a place.",
            "",
            f"Source: {series.source}, indicator {series.indicator}. Every "
            "figure is the published value, unaltered. Everything on screen and "
            "in the audio is rendered from original code written for this "
            "channel: no stock footage, no stock music, no generative-AI "
            "footage or voice.",
            "",
            "#data #dataviz #statistics #ranking #world",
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
