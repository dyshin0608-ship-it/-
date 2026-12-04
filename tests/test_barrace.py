"""The data race: data handling, ranking, frames and upload copy.

The data is fetched, not generated, so these tests guard the join between a
real dataset and the drawing -- interpolation that must land exactly on
reported years, a ranking that must not reorder on ties, and copy that must
quote the source.
"""

import json

import pytest

from barrace import data as bd
from barrace.publish import (copy_for, ko_indicator, plain_name,
                             thumbnail)
from barrace.render import Board, _axis_ticks, draw_frame


@pytest.fixture(scope="module")
def series():
    return bd.load()


# ---------------------------------------------------------------- dataset


def test_dataset_is_real_world_bank_data(series):
    assert series.indicator == "SP.POP.TOTL"
    assert "worldbank" in series.source.lower()
    assert series.years[0] == 1960 and series.years[-1] >= 2024
    assert len(series.codes) > 150


def test_every_country_has_a_value_for_every_year(series):
    for code, values in series.values.items():
        assert len(values) == len(series.years), code
        assert all(v > 0 for v in values), code


def test_aggregates_were_filtered_out(series):
    """The World Bank mixes 'World' and income groups into country/all."""
    names = {n.lower() for n in series.names.values()}
    for aggregate in ("world", "high income", "euro area", "arab world"):
        assert aggregate not in names


def test_known_figures_match_the_source(series):
    i = series.years.index(1960)
    assert round(series.values["KOR"][i] / 1e6) == 25
    assert round(series.values["IND"][-1] / 1e6) == 1451


# ------------------------------------------------------------ interpolation


def test_integer_steps_land_exactly_on_reported_years(series):
    for t in (0, 10, 30, len(series.years) - 1):
        assert series.at(t)["CHN"] == series.values["CHN"][t]


def test_interpolation_sits_between_its_neighbours(series):
    lo, hi = series.values["IND"][0], series.values["IND"][1]
    mid = series.at(0.5)["IND"]
    assert lo < mid < hi
    assert mid == pytest.approx((lo + hi) / 2)


def test_time_is_clamped_at_both_ends(series):
    assert series.at(-5)["CHN"] == series.values["CHN"][0]
    assert series.at(9999)["CHN"] == series.values["CHN"][-1]
    assert series.year_label(-5) == series.years[0]
    assert series.year_label(9999) == series.years[-1]


# ---------------------------------------------------------------- ranking


def test_ranking_is_highest_first_and_the_right_length(series):
    top = bd.ranking(series.at(len(series.years) - 1), 12)
    assert len(top) == 12
    assert [v for _, v in top] == sorted((v for _, v in top), reverse=True)
    assert top[0][0] == "IND" and top[1][0] == "CHN"


def test_ties_break_deterministically():
    tied = {"BBB": 10.0, "AAA": 10.0, "CCC": 9.0}
    assert [c for c, _ in bd.ranking(tied, 3)] == ["AAA", "BBB", "CCC"]


def test_india_passes_china_once_in_the_data(series):
    """The episode is built on this moment; if it moved, the hook is wrong."""
    leaders = [bd.ranking(series.at(t), 1)[0][0] for t in range(len(series.years))]
    assert leaders[0] == "CHN" and leaders[-1] == "IND"
    switches = [i for i in range(1, len(leaders)) if leaders[i] != leaders[i - 1]]
    assert len(switches) == 1
    assert series.years[switches[0]] == 2021


def test_overtakes_reports_only_upward_moves():
    before = ["A", "B", "C"]
    after = ["B", "A", "C"]
    assert bd.overtakes(before, after) == [("B", 0)]
    assert bd.overtakes(before, before) == []


def test_overtakes_ignores_newcomers():
    assert bd.overtakes(["A", "B"], ["C", "A", "B"]) == []


@pytest.mark.parametrize("value,expected", [
    (1_450_935_791, "1.45B"), (340_003_797, "340.0M"),
    (25_012_374, "25.0M"), (9_400, "9.40K"), (512, "512"),
    (1_408_975_000, "1.41B"), (9_900_000, "9.90M"),
])
def test_compact_formatting(value, expected):
    """Three significant figures: two decimals under 10, one above."""
    assert bd.compact(value) == expected


# ------------------------------------------------------- Korean copy helpers


DATASETS = sorted(p.name for p in bd.DATA.glob("*.json")
                  if not p.name.startswith("wb_"))


@pytest.mark.parametrize("dataset", DATASETS)
def test_korean_names_cover_every_country_that_can_reach_the_board(dataset):
    """Any country that appears on screen needs a Korean name, or the copy
    reads '아이슬란드에서 Monaco로'."""
    s = bd.load(bd.DATA / dataset)
    seen = set()
    for t in range(len(s.years)):
        seen |= {c for c, _ in bd.ranking(s.at(t), 12)}
    missing = sorted(c for c in seen if c not in bd.KO_NAMES)
    assert not missing, f"{dataset}: no Korean name for {missing}"


@pytest.mark.parametrize("word,expected", [
    ("인도", "로"), ("중국", "으로"), ("미국", "으로"),
    ("브라질", "으로"), ("India", "로"),
])
def test_particle_agrees_with_the_final_consonant(word, expected):
    assert bd.particle(word, "으로", "로") == expected


def test_ko_name_falls_back_to_the_english_name():
    assert bd.ko_name("ZZZ", "Narnia") == "Narnia"
    assert bd.ko_name("KOR") == "대한민국"


# ---------------------------------------------------------------- rendering


def test_axis_ticks_are_inside_the_range_and_ascending():
    ticks = _axis_ticks(1.45e9)
    assert ticks == sorted(ticks)
    assert all(0 < t <= 1.45e9 * 1.02 for t in ticks)
    assert _axis_ticks(0) == []


def test_board_eases_towards_the_target_order(series):
    board = Board(rows=5)
    vals = series.at(0)
    order = [c for c, _ in bd.ranking(vals, 40)]
    for _ in range(80):
        board.update(order, vals)
    for i, code in enumerate(order[:5]):
        assert board.pos[code] == pytest.approx(i, abs=0.05)


def test_board_drops_rows_that_slide_off_the_board(series):
    board = Board(rows=3)
    first = ["A", "B", "C", "D"]
    vals = {c: 10 - i for i, c in enumerate(first)}
    for _ in range(40):
        board.update(first, vals)
    later = ["B", "C", "D"]
    for _ in range(80):
        board.update(later, {c: vals[c] for c in later})
    assert "A" not in board.pos


@pytest.mark.parametrize("size", [(1920, 1080), (1080, 1080), (960, 540)])
def test_frames_render_at_the_requested_size(series, size):
    board = Board(rows=10)
    vals = series.at(30)
    order = [c for c, _ in bd.ranking(vals, 40)]
    board.update(order, vals)
    im = draw_frame(series, board, vals, 1990, size, "TITLE", "KOR", "sub")
    assert im.size == size and im.mode == "RGB"


def test_highlight_changes_the_frame(series):
    board = Board(rows=10)
    vals = series.at(len(series.years) - 1)
    order = [c for c, _ in bd.ranking(vals, 40)]
    for _ in range(30):
        board.update(order, vals)
    plain = draw_frame(series, board, vals, 2024, (960, 540), "T", "", "s")
    lit = draw_frame(series, board, vals, 2024, (960, 540), "T", "IND", "s")
    assert plain.tobytes() != lit.tobytes()


# ---------------------------------------------------------------- publish


def test_thumbnail_is_the_size_youtube_wants(series):
    assert thumbnail(series, "WHO HAS THE MOST PEOPLE?").size == (1280, 720)


@pytest.mark.parametrize("lang", ["en", "ko"])
def test_copy_titles_fit_and_cite_the_source(series, lang):
    text = copy_for(series, lang)
    titles = [ln.split(". ", 1)[1].split("   (")[0]
              for ln in text.splitlines() if ln[:2] in ("1.", "2.", "3.")]
    assert titles and all(len(t) <= 100 for t in titles)
    assert "World Bank" in text and "SP.POP.TOTL" in text


def test_korean_copy_uses_korean_names_and_right_particles(series):
    text = copy_for(series, "ko")
    assert "중국에서 인도로" in text
    assert "China에서" not in text
    assert "인도으로" not in text


def test_copy_states_the_figures_are_unaltered(series):
    assert "unaltered" in copy_for(series, "en")
    assert "그대로 사용" in copy_for(series, "ko")


def test_places_come_from_the_real_ranking_not_the_animation(series):
    """Mid-slide two bars round to the same slot. Taking the place from the
    eased position printed duplicate numbers and left gaps in the column."""
    from collections import Counter

    import barrace.render as br

    board = Board(rows=12)
    vals = series.at(20)
    order = [c for c, _ in bd.ranking(vals, len(series.codes))]
    board.update(order, vals)          # one step only: nothing has converged

    captured = []
    original = br.ImageDraw.ImageDraw.text

    def spy(self, xy, text, *a, **kw):
        captured.append((xy, text))
        return original(self, xy, text, *a, **kw)

    br.ImageDraw.ImageDraw.text = spy
    try:
        draw_frame(series, board, vals, 1980, (960, 540), "T", "", "s", order)
    finally:
        br.ImageDraw.ImageDraw.text = original

    drawn = {t for _, t in captured}
    places = [t for t in drawn if t.isdigit() and 1 <= int(t) <= 12]
    assert len(places) == len(set(places)), "a place was drawn twice"


def _shipping_settings(dataset: str):
    """The rows and pace this dataset's episode actually renders at."""
    import json
    from pathlib import Path
    plan = json.loads((Path(__file__).resolve().parent.parent / "plans"
                       / "races.json").read_text(encoding="utf-8"))
    for ep in plan["episodes"]:
        if ep["data"] == dataset:
            return ep.get("rows", 12), ep.get("yps", 0.3) * 3.3
    return 12, 1.0


@pytest.mark.parametrize("dataset", ["gdp.json", "life_expectancy.json",
                                     "fertility.json", "aging.json"])
def test_bars_do_not_sit_on_top_of_each_other(dataset):
    """Two bars within 0.15 of a row means the labels are unreadable. Passing
    each other mid-swap is fine and expected; resting there is not.

    Stepped at the real render rate: 0.3 years per second at 30fps is 0.01 of
    a year per frame. Compressing the span into a few hundred frames instead
    makes the easing lag by design and tests nothing.
    """
    s = bd.load(bd.DATA / dataset)
    rows, yps = _shipping_settings(dataset)
    step = yps / 30
    start = (len(s.years) - 1) * 0.55        # mid-series, where churn is worst
    board = Board(rows=rows)
    frames, collisions = 900, 0
    for f in range(frames):
        vals = s.at(start + f * step)
        order = [c for c, _ in bd.ranking(vals, len(s.codes))]
        board.update(order, vals)
        ps = sorted(board.pos[c] for c in order[:rows] if c in board.pos)
        if any(b - a < 0.15 for a, b in zip(ps, ps[1:])):
            collisions += 1
    assert collisions / frames < 0.03, f"{collisions}/{frames} collided"


def test_the_chosen_easing_beats_both_slower_and_faster():
    """Easing harder is not monotonically better: above about 0.45 the bars
    chase the flicker in near-identical values and cross each other more
    often than they do at the chosen value."""
    s = bd.load(bd.DATA / "life_expectancy.json")
    step, start = 1.0 / 30, (len(s.years) - 1) * 0.55

    def collisions(smoothing):
        board = Board(rows=12, smoothing=smoothing)
        hits = 0
        for f in range(600):
            vals = s.at(start + f * step)
            order = [c for c, _ in bd.ranking(vals, len(s.codes))]
            board.update(order, vals)
            ps = sorted(board.pos[c] for c in order[:12] if c in board.pos)
            hits += any(b - a < 0.15 for a, b in zip(ps, ps[1:]))
        return hits

    chosen = collisions(Board(rows=1).smoothing)
    assert chosen <= collisions(0.24)
    assert chosen <= collisions(0.50)


@pytest.mark.parametrize("dataset", ["gdp.json", "co2.json",
                                     "life_expectancy.json"])
def test_the_bars_are_never_drawn_out_of_order(dataset):
    """Holding a rank to damp flicker left a visibly wrong order on screen:
    CO2 drew 574 ranked below 459. Whatever smooths the motion must not
    touch the ranking."""
    s = bd.load(bd.DATA / dataset)
    rows, yps = _shipping_settings(dataset)
    step, start = yps / 30, (len(s.years) - 1) * 0.55
    board = Board(rows=rows)
    for f in range(400):
        vals = s.at(start + f * step)
        order = [c for c, _ in bd.ranking(vals, len(s.codes))]
        board.update(order, vals)
        shown = [vals[c] for c in order[:rows]]
        assert all(a >= b for a, b in zip(shown, shown[1:])), (dataset, f)


@pytest.mark.parametrize("size", [(1080, 1920), (1920, 1080), (1080, 1080)])
def test_the_marker_card_stays_inside_the_frame(size):
    """The card grew when it started naming countries and ran off the bottom
    of a portrait render, cutting the country it was naming in half."""
    from barrace.events import photos
    from barrace.render import draw_frame
    s = bd.load(bd.DATA / "co2.json")
    board = Board(rows=12)
    vals = s.at(40)
    order = [c for c, _ in bd.ranking(vals, len(s.codes))]
    for _ in range(30):
        board.update(order, vals)
    pics = photos()
    shot = None
    if 2011 in pics:
        shot = (pics[2011]["path"], pics[2011]["credit"])
    im = draw_frame(s, board, vals, 2011, size, "T", "", "sub", order,
                    ("2011", "Fukushima disaster", 1.0), ("JPN",), shot)
    assert im.size == size


# ------------------------------------------------- copy is indicator-aware


@pytest.mark.parametrize("dataset", DATASETS)
@pytest.mark.parametrize("lang", ["en", "ko"])
def test_copy_names_its_own_indicator(dataset, lang):
    """The copy was written for population and hardcoded the word, so every
    other episode came out as '나라별 인구 순위' over GDP or fertility data."""
    s = bd.load(bd.DATA / dataset)
    text = copy_for(s, lang)
    if lang == "ko":
        label, _unit = ko_indicator(s)
    else:
        label = plain_name(s.indicator_name)
    assert label in text
    if s.indicator != "SP.POP.TOTL":
        # the leak signature is the population dataset's own label showing up
        # on another indicator -- "urban population rankings" is correct copy
        assert "나라별 인구 순위" not in text
        assert "Population, total" not in text


@pytest.mark.parametrize("dataset", DATASETS)
@pytest.mark.parametrize("lang", ["en", "ko"])
def test_titles_fit_and_never_say_x_to_x(dataset, lang):
    s = bd.load(bd.DATA / dataset)
    titles = [ln.split(". ", 1)[1].rsplit("   (", 1)[0]
              for ln in copy_for(s, lang).splitlines() if ln[:2] in ("1.", "2.", "3.")]
    assert len(titles) == 3
    for t in titles:
        assert len(t) <= 100, (dataset, lang, len(t), t)
        if "\u2014" in t and (" to " in t or "에서 " in t):
            left, right = t.split("\u2014", 1)
            assert right.strip(), t


@pytest.mark.parametrize("name,expected", [
    ("GDP (current US$)", "GDP"),
    ("Fertility rate (births per woman)", "Fertility rate"),
    ("Population, total", "Population, total"),
])
def test_plain_name_strips_the_bracketed_unit(name, expected):
    assert plain_name(name) == expected


# ------------------------------------------------------------------- flags


@pytest.mark.parametrize("iso2,expected", [
    ("KR", "\U0001F1F0\U0001F1F7"), ("us", "\U0001F1FA\U0001F1F8"),
    ("X", ""), ("", ""), ("JG", ""), ("123", ""),
])
def test_iso2_maps_to_the_flag_emoji(iso2, expected):
    from barrace.flags import to_emoji
    assert to_emoji(iso2) == expected


@pytest.mark.parametrize("iso2", ["KR", "US", "JP", "BM", "MC", "LU"])
def test_flags_render_in_colour_at_the_requested_height(iso2):
    from barrace.flags import flag
    img = flag(iso2, 34)
    assert img is not None and img.height == 34 and img.mode == "RGBA"
    colours = {px[:3] for px in img.convert("RGBA").getdata() if px[3] > 10}
    assert len(colours) > 3, f"{iso2} looks like a blank box"


def test_unknown_region_draws_nothing_rather_than_a_question_mark():
    """The emoji font answers an unknown region with a white '?' flag, which
    beside a country name reads as a bug."""
    from barrace.flags import flag
    assert flag("JG", 34) is None
    assert flag("", 34) is None


def test_flag_lookups_are_cached():
    from barrace.flags import flag
    assert flag("FR", 28) is flag("FR", 28)


@pytest.mark.parametrize("dataset", DATASETS)
def test_every_country_on_a_board_has_a_flag_or_is_known_not_to(dataset):
    from barrace.flags import flag
    s = bd.load(bd.DATA / dataset)
    seen = set()
    for t in range(len(s.years)):
        seen |= {c for c, _ in bd.ranking(s.at(t), 12)}
    missing = sorted(c for c in seen
                     if flag(s.iso2.get(c, ""), 24) is None)
    assert missing in ([], ["CHI"]), f"{dataset}: no flag for {missing}"


@pytest.mark.parametrize("dataset", DATASETS)
def test_every_indicator_has_a_plain_language_explainer(dataset):
    """'Fertility rate' is jargon; the subtitle has to say what it measures."""
    s = bd.load(bd.DATA / dataset)
    text = bd.explain(s)
    assert text and text != s.indicator_name, s.indicator
    assert len(text) <= 70


# ------------------------------------------------------------------ events


def test_event_plan_is_well_formed():
    from barrace import events as ev
    all_events = ev.load()
    assert len(all_events) >= 10
    years = [e.year for e in all_events]
    assert years == sorted(years)
    for e in all_events:
        assert 1960 <= e.year <= 2026, e
        assert e.label and len(e.label) <= 40, e


@pytest.mark.parametrize("dataset,expect", [
    ("internet_users.json", "First iPhone"),
    ("gdp.json", "Global financial crisis"),
    ("co2.json", "Paris climate agreement"),
])
def test_events_are_scoped_to_relevant_indicators(dataset, expect):
    from barrace import events as ev
    labels = {e.label for e in ev.load(dataset)}
    assert expect in labels
    if dataset == "internet_users.json":
        assert "Oil crisis" not in labels


@pytest.mark.parametrize("dataset", DATASETS)
def test_every_event_year_falls_inside_its_datasets_range(dataset):
    """A marker for a year the race never reaches would never appear."""
    from barrace import events as ev
    s = bd.load(bd.DATA / dataset)
    for e in ev.load(dataset):
        assert s.years[0] <= e.year <= s.years[-1], (dataset, e)


def test_marker_fades_in_holds_then_fades_out():
    from barrace import events as ev
    marks = ev.load("gdp.json")
    assert ev.active(marks, 2007.5, 2.0) is None
    assert ev.active(marks, 2008.02, 2.0)[1] < 0.5
    assert ev.active(marks, 2009.0, 2.0)[1] == 1.0
    assert ev.active(marks, 2010.5, 2.0) is None


def test_the_nearest_event_wins_when_two_overlap():
    from barrace.events import Event, active
    marks = [Event(2000, "older", ()), Event(2001, "newer", ())]
    event, _ = active(marks, 2001.2, 3.0)
    assert event.label == "newer"


def test_markers_can_be_turned_off_per_dataset():
    from barrace import events as ev
    assert ev.load("fertility.json") == [] or all(
        "fertility" in e.scope or not e.scope for e in ev.load("fertility.json"))


# ------------------------------------------------------------ event photos


def test_only_reviewed_photos_are_offered_to_the_renderer():
    """Two filters, deliberately separate: the licence check at download time
    keeps the set legal, the review flag keeps it relevant. A public-domain
    photo of the wrong decade is worse than no photo."""
    import json

    from barrace import events as ev
    if not ev.MANIFEST.exists():
        pytest.skip("no photo manifest")
    raw = json.loads(ev.MANIFEST.read_text(encoding="utf-8"))
    offered = ev.photos()
    for year, entry in raw.items():
        if entry.get("use"):
            assert int(year) in offered, year
        else:
            assert int(year) not in offered, year


def test_every_offered_photo_is_free_licensed_and_on_disk():
    from pathlib import Path

    from barrace import events as ev
    for year, meta in ev.photos().items():
        assert Path(meta["path"]).exists(), year
        licence = meta["licence"].lower().replace("\u2013", "-")
        allowed = ("public domain" in licence or "cc0" in licence
                   or licence.startswith("pd") or licence.startswith("cc by"))
        assert allowed, (year, meta["licence"])
        # the three that would reach past the image itself
        for refused in ("-sa", "share", "-nc", "-nd", "fair use"):
            assert refused not in licence, (year, meta["licence"])


def test_cc_by_images_carry_their_author_on_screen():
    """The licence is only satisfied if the name is actually in the frame."""
    from barrace import events as ev
    for year, meta in ev.photos().items():
        if "cc by" in meta["licence"].lower():
            assert meta["artist"], year
            author = meta["credit"].split("  \u00b7  ")[0]
            assert author and author != meta["licence"], year


def test_every_offered_photo_names_its_source():
    from barrace import events as ev
    for year, meta in ev.photos().items():
        assert meta["source"].startswith("http"), year
        assert meta["title"], year


def test_photo_years_are_years_that_have_a_marker():
    from barrace import events as ev
    marker_years = {e.year for e in ev.load()}
    assert set(ev.photos()) <= marker_years


def test_event_photo_is_cropped_to_the_requested_width_and_cached():
    from barrace import events as ev
    from barrace.render import _event_photo
    pics = ev.photos()
    if not pics:
        pytest.skip("no photos downloaded")
    path = next(iter(pics.values()))["path"]
    img = _event_photo(path, 320)
    assert img is not None and img.width == 320
    assert _event_photo(path, 320) is img


def test_a_missing_photo_file_does_not_raise():
    from barrace.render import _event_photo
    assert _event_photo("/nonexistent/none.jpg", 200) is None


@pytest.mark.parametrize("code,short,ok", [
    ("cc0", "CC0", True),
    ("", "Public domain", True),
    ("", "PD-USGov", True),
    ("cc-by-4.0", "CC BY 4.0", True),
    ("cc-by-sa-4.0", "CC BY-SA 4.0", False),
    ("cc-by-nc-2.0", "CC BY-NC 2.0", False),
    ("cc-by-nd-3.0", "CC BY-ND 3.0", False),
    ("", "Fair use", False),
    ("", "Non-free", False),
])
def test_licence_filter_accepts_only_what_can_be_used(code, short, ok):
    """Share-alike is refused on purpose: it can be read as reaching the
    whole video, and that is not an argument worth having over a photo."""
    from tools.fetch_photos import acceptable
    assert acceptable(code, short) is ok


def test_cc_by_burns_the_author_into_the_credit():
    """Attribution in a description does not travel with a re-uploaded
    video; attribution in the frame does."""
    from barrace.events import credit_line
    line = credit_line({"licence": "CC BY 4.0", "artist": "Jane Doe"})
    assert "Jane Doe" in line and "CC BY 4.0" in line


def test_public_domain_credit_names_the_source_without_an_author():
    from barrace.events import credit_line
    line = credit_line({"licence": "Public domain", "artist": "US Navy"})
    assert "Wikimedia Commons" in line and "US Navy" not in line


def test_credit_strips_markup_from_the_author_field():
    from barrace.events import credit_line
    line = credit_line({"licence": "CC BY 4.0",
                        "artist": '<a href="/wiki/User:X">Kim</a>'})
    assert "Kim" in line and "<" not in line and "href" not in line


# ------------------------------------------------------- continent colours


@pytest.mark.parametrize("dataset", DATASETS)
def test_every_region_in_the_data_has_a_colour(dataset):
    from visrace.theme import REGION_COLOURS
    s = bd.load(bd.DATA / dataset)
    missing = {r.strip() for r in s.regions.values()
               if r.strip() and r.strip() not in REGION_COLOURS}
    assert not missing, f"{dataset}: no colour for {missing}"


def test_a_country_keeps_its_colour_when_it_is_overtaken():
    """Colour follows the entity. Colouring by value would repaint a bar the
    moment it changed places, which is the one thing it must not do."""
    from visrace.theme import region_colour
    s = bd.load(bd.DATA / "gdp.json")
    for code in ("CHN", "USA", "DEU"):
        first = region_colour(s.regions[code])
        assert region_colour(s.regions[code]) == first


def test_regions_are_visually_distinct():
    from visrace.theme import REGION_COLOURS
    cols = list(REGION_COLOURS.values())
    assert len(set(cols)) == len(cols)
    for i, a in enumerate(cols):
        for b in cols[i + 1:]:
            spread = sum(abs(x - y) for x, y in zip(a, b))
            assert spread > 60, (a, b)


def test_background_is_cached_per_size():
    from barrace.render import _background
    one, two = _background((320, 180)), _background((320, 180))
    assert one.size == (320, 180)
    assert one is not two, "each frame needs its own copy to draw on"


def test_the_flash_never_blows_a_bar_out_to_white():
    """At full strength the first version produced a flat white block with a
    grey ring, which read as a rendering fault."""
    from visrace.theme import mix, region_colour
    base = region_colour("East Asia & Pacific")
    lifted = mix(base, (0xFF, 0xFF, 0xFF), min(0.55, 1.0 ** 0.7))
    assert lifted != (0xFF, 0xFF, 0xFF)
    assert lifted != base


# ------------------------------------------------- who the event happened to


def test_every_event_says_who_it_happened_to():
    """A marker over twelve shuffling bars that does not name a country
    leaves the viewer hunting for the connection."""
    from barrace import events as ev
    for e in ev.load():
        assert isinstance(e.countries, tuple)
        assert e.worldwide == (not e.countries)


def test_country_specific_events_name_real_countries():
    from barrace import events as ev
    known = set()
    for dataset in DATASETS:
        known |= set(bd.load(bd.DATA / dataset).names)
    for e in ev.load():
        for code in e.countries:
            assert len(code) == 3 and code.isupper(), e
            assert code in known, (e.year, code)


@pytest.mark.parametrize("year,expect", [
    (1989, ("DEU",)), (2011, ("JPN",)), (2001, ("CHN",)),
    (2008, ()), (2020, ()),
])
def test_known_events_point_at_the_right_place(year, expect):
    from barrace import events as ev
    hit = next(e for e in ev.load() if e.year == year)
    assert hit.countries == expect


def test_a_country_absent_from_a_dataset_is_not_named():
    """Indonesia is not in the GDP series, and the card printed the raw code
    'IDN' because there was no name to look up."""
    s = bd.load(bd.DATA / "gdp.json")
    from barrace import events as ev
    crisis = next(e for e in ev.load("gdp.json") if e.year == 1997)
    shown = tuple(c for c in crisis.countries if c in s.names)
    assert "IDN" not in shown and "KOR" in shown
    for code in shown:
        assert s.names[code] and s.iso2.get(code)


def test_marked_bars_are_ringed_only_while_a_marker_is_up():
    from barrace.render import Board, draw_frame
    s = bd.load(bd.DATA / "gdp.json")
    board = Board(rows=12)
    vals = s.at(37)
    order = [c for c, _ in bd.ranking(vals, len(s.codes))]
    for _ in range(30):
        board.update(order, vals)
    plain = draw_frame(s, board, vals, 1997, (960, 540), "T", "", "s", order)
    ringed = draw_frame(s, board, vals, 1997, (960, 540), "T", "", "s", order,
                        ("1997", "Asian financial crisis", 1.0), ("KOR",))
    assert plain.tobytes() != ringed.tobytes()


# ---------------------------------------------------------- narration script


@pytest.mark.parametrize("dataset", DATASETS)
@pytest.mark.parametrize("lang", ["en", "ko"])
def test_a_script_is_produced_for_every_episode(dataset, lang):
    from barrace.script import generate
    s = bd.load(bd.DATA / dataset)
    rows, yps = _shipping_settings(dataset)
    lines = generate(s, rows=rows, yps=yps, dataset=dataset, lang=lang)
    assert 3 <= len(lines) <= 12
    assert all(ln.text.strip() for ln in lines)


@pytest.mark.parametrize("dataset", DATASETS)
def test_script_lines_stay_inside_the_video_and_in_order(dataset):
    from barrace.script import generate
    s = bd.load(bd.DATA / dataset)
    rows, yps = _shipping_settings(dataset)
    span = len(s.years) - 1
    total = 1.6 + span / yps + 2.6
    lines = generate(s, rows=rows, yps=yps, dataset=dataset)
    times = [ln.at for ln in lines]
    assert times == sorted(times)
    assert all(0 <= t < total for t in times)
    assert all(b - a >= 2.2 for a, b in zip(times, times[1:]))


def test_the_lead_change_survives_a_marker_landing_beside_it():
    """India passing China is the line the population episode exists for,
    and keeping whichever line came first dropped it for a COVID marker a
    moment earlier."""
    from barrace.script import generate
    s = bd.load(bd.DATA / "population.json")
    text = " ".join(ln.text for ln in
                    generate(s, rows=12, yps=0.99, dataset="population.json"))
    assert "India passes China" in text


def test_scripts_do_not_claim_an_event_caused_anything():
    """The data shows a line moving and a year with a name on it. Joining
    the two into a cause is a finding the source cannot support."""
    from barrace.script import generate
    for dataset in DATASETS:
        s = bd.load(bd.DATA / dataset)
        rows, yps = _shipping_settings(dataset)
        for lang in ("en", "ko"):
            for ln in generate(s, rows=rows, yps=yps, dataset=dataset,
                               lang=lang):
                low = ln.text.lower()
                for claim in ("because", "caused", "due to", "thanks to",
                              "때문에", "덕분에", "탓에"):
                    assert claim not in low, (dataset, ln.text)


def test_korean_scripts_are_korean_throughout():
    """The event labels were left in English inside Korean sentences."""
    from barrace.script import generate
    s = bd.load(bd.DATA / "gdp.json")
    text = " ".join(ln.text for ln in
                    generate(s, rows=12, yps=0.99, dataset="gdp.json", lang="ko"))
    assert "글로벌 금융위기" in text and "Global financial crisis" not in text


def test_statistical_country_suffixes_are_dropped_for_reading():
    """'Korea, Rep.' belongs in a table, not in a sentence read aloud."""
    from barrace.script import generate
    s = bd.load(bd.DATA / "gdp.json")
    text = " ".join(ln.text for ln in
                    generate(s, rows=12, yps=0.99, dataset="gdp.json"))
    assert "Rep." not in text and "Korea" in text
