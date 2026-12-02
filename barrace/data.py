"""Loading and interpolating a ranked time series.

The dataset is real and fetched, never generated: a video whose whole claim is
that the picture is the data cannot invent the data. `data/population.json`
carries the World Bank series together with the indicator code and the fetch
date, so any frame can be traced back to a source.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"


@dataclass
class Series:
    indicator: str
    indicator_name: str
    unit: str
    source: str
    years: List[int]
    names: Dict[str, str]
    regions: Dict[str, str]
    #: ISO 3166-1 alpha-2, used to pick the flag
    iso2: Dict[str, str]
    values: Dict[str, List[float]]

    @property
    def codes(self) -> List[str]:
        return list(self.values)

    def at(self, t: float) -> Dict[str, float]:
        """Values at a fractional year index, linearly interpolated.

        Interpolation is what makes the bars glide instead of jumping once a
        year; it is presentation only, and every integer t lands exactly on a
        reported figure.
        """
        if t <= 0:
            return {c: v[0] for c, v in self.values.items()}
        last = len(self.years) - 1
        if t >= last:
            return {c: v[last] for c, v in self.values.items()}
        i = int(t)
        f = t - i
        return {c: v[i] + (v[i + 1] - v[i]) * f for c, v in self.values.items()}

    def year_label(self, t: float) -> int:
        idx = max(0, min(len(self.years) - 1, int(round(t))))
        return self.years[idx]


#: One plain sentence per indicator, shown under the title. "GDP" and
#: "fertility rate" are jargon to most of the audience, and a ranking nobody
#: can read is a ranking nobody watches.
EXPLAINERS = {
    "SP.POP.TOTL": "How many people live in each country",
    "NY.GDP.MKTP.CD": "Everything a country produces in a year, added up",
    "NY.GDP.PCAP.CD": "That yearly output, divided by the number of people",
    "SP.DYN.LE00.IN": "How many years a newborn can expect to live",
    "SP.URB.TOTL": "How many people live in towns and cities",
    "IT.NET.USER.ZS": "Share of people who use the internet",
    "MS.MIL.XPND.CD": "What each country spends on its armed forces in a year",
    "SP.DYN.TFRT.IN": "Children born per woman over a lifetime",
    "SP.POP.65UP.TO.ZS": "Share of people aged 65 or older",
    "EN.GHG.CO2.MT.CE.AR5": "Carbon dioxide released in a year",
    "NE.EXP.GNFS.CD": "The value of everything a country sells abroad",
}


def explain(series: "Series") -> str:
    return EXPLAINERS.get(series.indicator, series.indicator_name)


def load(path: str | Path = DATA / "population.json") -> Series:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return Series(
        indicator=raw["indicator"],
        indicator_name=raw["indicator_name"],
        unit=raw.get("unit", ""),
        source=raw["source"],
        years=raw["years"],
        names={c: d["name"] for c, d in raw["countries"].items()},
        regions={c: d.get("region", "") for c, d in raw["countries"].items()},
        iso2={c: (d.get("iso2") or "") for c, d in raw["countries"].items()},
        values={c: [float(v) for v in d["values"]] for c, d in raw["countries"].items()},
    )


def ranking(values: Dict[str, float], top: int) -> List[Tuple[str, float]]:
    """The visible leaderboard, highest first. Ties break on code for stability."""
    ordered = sorted(values.items(), key=lambda kv: (-kv[1], kv[0]))
    return ordered[:top]


def overtakes(before: Sequence[str], after: Sequence[str]) -> List[Tuple[str, int]]:
    """Codes that moved up a place, with the place they reached.

    Only upward moves are reported: an overtake is an event with an actor, and
    sounding both sides of every swap would double every note.
    """
    pos_before = {c: i for i, c in enumerate(before)}
    moved = []
    for i, c in enumerate(after):
        was = pos_before.get(c)
        if was is not None and i < was:
            moved.append((c, i))
    return moved


def compact(value: float) -> str:
    """1_450_935_791 -> '1.45B'. Axis labels have to fit beside the bar.

    Small magnitudes keep their decimals: these datasets also carry fertility
    rates and percentages, where rounding 6.12 to "6" throws away the whole
    difference between first place and tenth.
    """
    v = float(value)
    for limit, suffix in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(v) >= limit:
            scaled = v / limit
            return f"{scaled:.2f}{suffix}" if scaled < 10 else f"{scaled:.1f}{suffix}"
    if abs(v) >= 100:
        return f"{v:.0f}"
    if abs(v) >= 10:
        return f"{v:.1f}"
    return f"{v:.2f}"


# --------------------------------------------------------------------------
# Korean names and particles, for the Korean upload copy.
#
# The World Bank returns English names only. The video stays in English, but
# "China에서 India으로" is wrong twice over: the names are untranslated and the
# particle does not agree with the final consonant.
# --------------------------------------------------------------------------

KO_NAMES = {
    "CHN": "중국", "IND": "인도", "USA": "미국", "IDN": "인도네시아",
    "PAK": "파키스탄", "NGA": "나이지리아", "BRA": "브라질", "BGD": "방글라데시",
    "RUS": "러시아", "ETH": "에티오피아", "MEX": "멕시코", "JPN": "일본",
    "EGY": "이집트", "PHL": "필리핀", "COD": "콩고민주공화국", "VNM": "베트남",
    "IRN": "이란", "TUR": "튀르키예", "DEU": "독일", "THA": "태국",
    "GBR": "영국", "FRA": "프랑스", "ITA": "이탈리아", "ZAF": "남아프리카공화국",
    "TZA": "탄자니아", "MMR": "미얀마", "KEN": "케냐", "KOR": "대한민국",
    "COL": "콜롬비아", "ESP": "스페인", "UKR": "우크라이나", "ARG": "아르헨티나",
    "DZA": "알제리", "SDN": "수단", "UGA": "우간다", "IRQ": "이라크",
    "POL": "폴란드", "CAN": "캐나다", "AFG": "아프가니스탄", "MAR": "모로코",
    "SAU": "사우디아라비아", "PER": "페루", "MYS": "말레이시아", "AUS": "호주",
    # every country that reaches a top-12 board in any of the shipped datasets
    "AND": "안도라", "AGO": "앙골라", "AUT": "오스트리아", "BHS": "바하마",
    "BEL": "벨기에", "BEN": "베냉", "BMU": "버뮤다", "BGR": "불가리아",
    "BFA": "부르키나파소", "BDI": "부룬디", "CAF": "중앙아프리카공화국",
    "TCD": "차드", "CHI": "채널 제도", "CIV": "코트디부아르", "HRV": "크로아티아",
    "CZE": "체코", "DNK": "덴마크", "DOM": "도미니카공화국", "EST": "에스토니아",
    "FRO": "페로 제도", "FIN": "핀란드", "PYF": "프랑스령 폴리네시아",
    "GIB": "지브롤터", "GRC": "그리스", "HKG": "홍콩", "ISL": "아이슬란드",
    "IRL": "아일랜드", "IMN": "맨섬", "ISR": "이스라엘", "JOR": "요르단",
    "KWT": "쿠웨이트", "LVA": "라트비아", "LBY": "리비아",
    "LIE": "리히텐슈타인", "LTU": "리투아니아", "LUX": "룩셈부르크",
    "MAC": "마카오", "MWI": "말라위", "MLI": "말리", "MLT": "몰타",
    "MHL": "마셜 제도", "MRT": "모리타니", "MCO": "모나코", "MOZ": "모잠비크",
    "NLD": "네덜란드", "NZL": "뉴질랜드", "NER": "니제르",
    "MNP": "북마리아나 제도", "NOR": "노르웨이", "OMN": "오만", "PRT": "포르투갈",
    "PRI": "푸에르토리코", "ROU": "루마니아", "RWA": "르완다", "WSM": "사모아",
    "SMR": "산마리노", "SRB": "세르비아", "SGP": "싱가포르", "SVN": "슬로베니아",
    "SOM": "소말리아", "SSD": "남수단", "SWE": "스웨덴", "CHE": "스위스",
    "SYR": "시리아", "ARE": "아랍에미리트", "VEN": "베네수엘라",
    "VIR": "미국령 버진아일랜드", "YEM": "예멘",
}


def ko_name(code: str, fallback: str = "") -> str:
    return KO_NAMES.get(code, fallback or code)


def _has_final_consonant(word: str) -> bool | None:
    """True/False for a Hangul-final word, None when the ending is not Hangul."""
    for ch in reversed(word.strip()):
        if ch.isspace() or not ch.isalnum():
            continue
        if "가" <= ch <= "힣":
            return (ord(ch) - 0xAC00) % 28 != 0
        return None
    return None


def particle(word: str, after_consonant: str, after_vowel: str) -> str:
    """Pick the agreeing particle, e.g. particle(name, '으로', '로')."""
    final = _has_final_consonant(word)
    if final is None:            # a Latin name: the vowel form reads better
        return after_vowel
    return after_consonant if final else after_vowel
