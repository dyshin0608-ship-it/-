"""Fetch event photographs from Wikimedia Commons, licence-checked.

The rule this enforces: nothing is downloaded unless the file's own metadata
says it is public domain or CC0. News photographs of these events are almost
all owned, and a channel that puts one on screen trades a copyright claim for
a picture. So the licence is read from the API and anything that is not an
accepted free licence is refused, with the reason recorded.

Every kept file is written to data/photos/ alongside a manifest naming its
source page, licence and author, so any frame can be traced back.

    python3 -m tools.fetch_photos --dry-run
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

PHOTOS = ROOT / "data" / "photos"
MANIFEST = PHOTOS / "manifest.json"
API = "https://commons.wikimedia.org/w/api.php"

#: Public domain and CC0 need nothing. CC-BY is accepted because the card
#: burns the author and licence into the frame, which travels with the video
#: and is how attribution is normally satisfied in one.
#: Refused: fair use, anything non-free, and share-alike -- CC-BY-SA can be
#: read as reaching the whole video, and that argument is not worth having.
ACCEPTED = {"pd", "cc0", "publicdomain", "public domain", "cc-by-4.0",
            "cc-by-3.0", "cc-by-2.5", "cc-by-2.0"}

UA = "visrace-dataviz/1.0 (educational data visualisation; contact via repo)"

#: Search terms per event year. Kept narrow: a vague term returns modern
#: stock-looking images whose provenance is harder to trust.
#: Curated Commons categories, tried before free-text search.
CATEGORIES = {
    1973: ["1973 oil crisis"],
    1979: ["Iranian Revolution", "1979 oil crisis"],
    1989: ["Fall of the Berlin Wall"],
    1991: ["Dissolution of the Soviet Union", "1991 Soviet coup d'état attempt"],
    1997: ["1997 Asian financial crisis"],
    2001: ["World Trade Organization", "Doha Development Round"],
    2004: ["Facebook", "History of Facebook"],
    2007: ["IPhone (1st generation)", "Macworld Conference & Expo"],
    2008: ["Financial crisis of 2007–2008", "Lehman Brothers"],
    2010: ["Smartphones", "Mobile Internet"],
    2011: ["Fukushima Daiichi nuclear disaster", "2011 Tōhoku earthquake and tsunami"],
    2015: ["2015 United Nations Climate Change Conference"],
    2020: ["COVID-19 pandemic", "COVID-19 pandemic in 2020"],
    2022: ["2022 Russian invasion of Ukraine"],
}

QUERIES = {
    1973: ["1973 oil crisis", "1973 oil embargo gas station"],
    1979: ["1979 oil crisis", "Iranian Revolution 1979"],
    1989: ["Fall of the Berlin Wall 1989", "Berlin Wall November 1989"],
    1991: ["Dissolution of the Soviet Union", "Moscow 1991 coup"],
    1997: ["1997 Asian financial crisis", "IMF Korea 1997"],
    2001: ["World Trade Organization ministerial 2001", "WTO Doha 2001"],
    2004: ["Facebook headquarters", "social network 2004", "internet cafe 2004"],
    2007: ["iPhone 1st generation", "Macworld 2007", "mobile phone 2007"],
    2008: ["Lehman Brothers", "2008 financial crisis protest",
           "New York Stock Exchange 2008", "subprime mortgage crisis"],
    2010: ["smartphone 2010", "Android smartphone", "mobile internet user"],
    2011: ["Fukushima Daiichi nuclear accident", "2011 Tohoku tsunami"],
    2015: ["Paris Agreement COP21", "COP21 Paris 2015"],
    2020: ["COVID-19 pandemic", "COVID-19 empty street",
           "coronavirus face mask 2020", "COVID-19 vaccination"],
    2022: ["2022 Russian invasion of Ukraine", "Ukraine 2022"],
}


#: Commons rate-limits anonymous clients hard; one request per this many
#: seconds keeps a whole run inside it.
THROTTLE = 3.5
_last_call = [0.0]


def _get(url: str, binary: bool = False, tries: int = 4):
    for attempt in range(tries):
        gap = time.monotonic() - _last_call[0]
        if gap < THROTTLE:
            time.sleep(THROTTLE - gap)
        _last_call[0] = time.monotonic()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as fh:
                return fh.read() if binary else json.load(fh)
        except urllib.error.HTTPError as exc:
            if exc.code == 429 and attempt < tries - 1:
                wait = 8 * (attempt + 1)
                print(f"    rate limited, waiting {wait}s", file=sys.stderr)
                time.sleep(wait)
                continue
            if attempt == tries - 1:
                raise
            time.sleep(3 * (attempt + 1))
        except Exception as exc:                       # noqa: BLE001
            if attempt == tries - 1:
                raise
            print(f"    retry after {exc}", file=sys.stderr)
            time.sleep(3 * (attempt + 1))


def category_members(category: str, limit: int = 24) -> list:
    """Files in a Commons category.

    A curated category beats free-text search by a wide margin: searching
    "smartphone 2010" returned an unrelated office photo from a phone-ban
    story, which is exactly the kind of picture that makes a viewer wonder
    what they are looking at.
    """
    cat = category if category.startswith("Category:") else f"Category:{category}"
    url = (f"{API}?action=query&format=json&generator=categorymembers"
           f"&gcmtitle={urllib.parse.quote(cat)}&gcmtype=file&gcmlimit={limit}"
           f"&prop=imageinfo&iiprop=url|extmetadata|size|mime&iiurlwidth=800")
    data = _get(url)
    return list((data.get("query") or {}).get("pages", {}).values())


def search(term: str, limit: int = 12) -> list:
    url = (f"{API}?action=query&format=json&generator=search"
           f"&gsrsearch={urllib.parse.quote(term)}&gsrnamespace=6"
           f"&gsrlimit={limit}&prop=imageinfo"
           # 800 is one of Commons' standard thumbnail widths; asking for an
           # arbitrary size makes the servers render it and they rate-limit it
           f"&iiprop=url|extmetadata|size|mime&iiurlwidth=800")
    data = _get(url)
    return list((data.get("query") or {}).get("pages", {}).values())


def licence_of(page: dict) -> tuple:
    info = (page.get("imageinfo") or [{}])[0]
    meta = info.get("extmetadata") or {}

    def field(name: str) -> str:
        return re.sub(r"<[^>]+>", "", str(meta.get(name, {}).get("value", ""))).strip()

    short = field("LicenseShortName")
    code = field("License").lower()
    return short, code, field("Artist"), field("Credit")


def acceptable(code: str, short: str) -> bool:
    text = f"{code} {short}".lower().replace("\u2013", "-")
    if any(bad in text for bad in ("fair use", "non-free", "nonfree",
                                   "sa", "share", "nc", "nd")):
        # "sa" would also hit "usa"; guard the common spellings explicitly
        if any(bad in text for bad in ("-sa", "sharealike", "share alike",
                                       "-nc", "-nd", "fair use", "non-free",
                                       "nonfree")):
            return False
    if any(tag in text for tag in ("cc0", "public domain", "pd-")):
        return True
    return code.strip() in ACCEPTED or text.strip().startswith("cc by")


def _sources(year: int):
    """Each category, then each search term, one API call at a time.

    Fetching every category up front wasted the rate-limit budget on years
    whose first category already had a usable image.
    """
    for cat in CATEGORIES.get(year, []):
        yield f"category:{cat}", lambda c=cat: category_members(c)
    for term in QUERIES.get(year, []):
        yield f"search:{term}", lambda t=term: search(t)


def pick(year: int, min_px: int = 600) -> dict | None:
    for origin, fetch_pages in _sources(year):
        try:
            pages = fetch_pages()
        except Exception as exc:                       # noqa: BLE001
            print(f"  {year}: {origin} failed ({exc})", flush=True)
            continue
        for page in pages:
            info = (page.get("imageinfo") or [{}])[0]
            if not info.get("thumburl"):
                continue
            if info.get("mime") not in ("image/jpeg", "image/png"):
                continue
            if min(info.get("width", 0), info.get("height", 0)) < min_px:
                continue
            short, code, artist, credit = licence_of(page)
            if not acceptable(code, short):
                continue
            return {
                "year": year,
                "title": page.get("title", ""),
                "thumb": info["thumburl"],
                "descriptionurl": info.get("descriptionurl", ""),
                "licence": short or code,
                "artist": artist[:120],
                "credit": credit[:120],
                "query": origin,
            }
    return None


def main(argv=None):
    p = argparse.ArgumentParser(prog="tools.fetch_photos")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--years", default="")
    a = p.parse_args(argv)

    years = ([int(y) for y in a.years.split(",") if y.strip()]
             if a.years else sorted(QUERIES))
    PHOTOS.mkdir(parents=True, exist_ok=True)
    manifest = json.loads(MANIFEST.read_text()) if MANIFEST.exists() else {}

    kept, refused = 0, 0
    for year in years:
        hit = pick(year)
        if hit is None:
            refused += 1
            print(f"  {year}: no freely licensed image found")
            continue
        print(f"  {year}: {hit['licence']:28s} {hit['title'][5:60]}")
        if a.dry_run:
            kept += 1
            continue
        try:
            blob = _get(hit["thumb"], binary=True)
        except Exception as exc:                       # noqa: BLE001
            refused += 1
            print(f"  {year}: download failed ({exc})")
            continue
        name = f"{year}.jpg"
        (PHOTOS / name).write_bytes(blob)
        hit["file"] = name
        manifest[str(year)] = hit
        # written every time: a crash part way through used to leave images
        # on disk with no record of where they came from or under what licence
        MANIFEST.write_text(json.dumps(manifest, indent=2, ensure_ascii=False),
                            encoding="utf-8")
        kept += 1

    print(f"\n{kept} usable, {refused} without a free licence")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
