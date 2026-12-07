"""Tests for the long-form ambient pipeline.

The two things that can silently ruin an hours-long upload are a bed that
loops and a claim on screen that is no longer true, so both are asserted
here rather than left to a listen-through nobody will do.
"""

from __future__ import annotations

import itertools
import subprocess
import wave
from pathlib import Path

import numpy as np
import pytest

from ambient import facts, sound
from ambient.build import Card, Plan, _filtergraph, fact_cards, render
from ambient.thumb import SIZE as THUMB_SIZE, Thumb
from ambient.thumb import render as render_thumb
from ambient.visual import FIELD, Field, PALETTES, lut


# --------------------------------------------------------------------- audio

def test_chunks_are_contiguous_and_bounded():
    bed = sound.Ambient(seed=7)
    for seconds in (1.0, 5.0, 20.0):
        block = bed.chunk(seconds)
        assert len(block) == int(seconds * sound.SAMPLE_RATE)
        assert np.abs(block).max() <= 1.0
        assert np.isfinite(block).all()


@pytest.mark.parametrize("seed", [7, 11, 13, 101, 20261207])
def test_bed_contains_no_exact_loop(seed: int):
    """Catch a literal repeat.

    A high correlation on its own means nothing here: twenty seconds is a
    whole number of cycles of the root, so any sustained chord lines up
    with itself. Only a near-perfect match is a loop.
    """
    bed = sound.Ambient(seed=seed)
    windows = [bed.chunk(20.0) for _ in range(8)]
    for a, b in itertools.combinations(windows, 2):
        r = abs(float(np.corrcoef(a, b)[0, 1]))
        assert r < 0.9, f"two windows are effectively identical (r={r:.2f})"


def _chords(seed: int, count: int) -> sound.Ambient:
    """Walk the harmony forward without rendering any audio.

    Rendering two hours of sound to check the chord order took nine
    minutes; the structure does not need the samples.
    """
    bed = sound.Ambient(seed=seed)
    while len(bed.changes) < count:
        bed.t = bed.next_chord_at
        bed._advance_chord()
    return bed


def test_chord_changes_are_not_on_a_grid():
    """Harmony must not move in step with the chunk size.

    This is the bug the first version had: chords only turned over at a
    chunk boundary, so the music moved on a twenty second grid.
    """
    bed = _chords(5, 60)
    times = [t for t, _ in bed.changes]
    gaps = np.diff(times)
    assert len(gaps) > 40
    assert gaps.std() > 2.0, "chord lengths barely vary"
    off_grid = [g for g in gaps if abs(g / sound.CHUNK_SECONDS
                                       - round(g / sound.CHUNK_SECONDS)) > 0.05]
    assert len(off_grid) > len(gaps) * 0.8, "chord lengths snap to the chunk"


@pytest.mark.parametrize("seed", [17, 29, 20261207])
def test_chord_sequence_does_not_repeat(seed: int):
    """Over a three hour run, no eight-chord stretch should come back."""
    bed = _chords(seed, 420)
    seq = [semi for _, semi in bed.changes]
    runs = [tuple(seq[i:i + 8]) for i in range(len(seq) - 8)]
    assert len(set(runs)) > len(runs) * 0.97, "the progression is cycling"


def test_chords_stay_in_key():
    bed = _chords(31, 200)
    allowed = set(sound.SCALE) | {d for p in sound.PROGRESSIONS for d in p}
    assert {semi for _, semi in bed.changes} <= allowed


def test_nothing_clicks_at_a_seam():
    """A click is a step far outside the local slope, not a large step.

    Measuring the absolute step was wrong: at a kilohertz the waveform
    legitimately moves 0.06 between samples. What matters is whether a
    chunk join or a chord change stands out from its neighbourhood.
    """
    bed = sound.Ambient(seed=23)
    chunks = [bed.chunk(20.0) for _ in range(12)]
    audio = np.concatenate(chunks)
    step = np.abs(np.diff(audio))
    typical = float(np.percentile(step, 99.9))

    seams = [i * 20 * sound.SAMPLE_RATE for i in range(1, len(chunks))]
    seams += [int(t * sound.SAMPLE_RATE) for t, _ in bed.changes if t > 1]
    for seam in seams:
        if 0 < seam < len(step):
            local = float(step[seam - 2:seam + 2].max())
            assert local < typical * 2.5, (
                f"seam at {seam / sound.SAMPLE_RATE:.1f}s steps {local:.4f} "
                f"against a typical {typical:.4f}")


def test_bed_never_goes_silent():
    bed = sound.Ambient(seed=13)
    for _ in range(8):
        block = bed.chunk(20.0)
        assert np.sqrt((block ** 2).mean()) > 0.01


def test_write_produces_the_requested_length(tmp_path: Path):
    path = sound.write(tmp_path / "bed.wav", 6.0)
    with wave.open(str(path)) as fh:
        assert fh.getnchannels() == 2
        assert fh.getframerate() == sound.SAMPLE_RATE
        assert abs(fh.getnframes() / sound.SAMPLE_RATE - 6.0) < 0.05


def test_bed_lands_at_a_sane_broadcast_level(tmp_path: Path):
    """Loud enough not to be turned up, quiet enough never to clip."""
    path = sound.write(tmp_path / "bed.wav", 40.0)
    with wave.open(str(path)) as fh:
        pcm = (np.frombuffer(fh.readframes(fh.getnframes()), dtype=np.int16)
               .astype(np.float32) / 32768.0)
    assert 0.11 < float(np.sqrt((pcm ** 2).mean())) < 0.23
    assert float(np.abs(pcm).max()) < 0.95, "no headroom left"


def test_write_fades_both_ends(tmp_path: Path):
    path = sound.write(tmp_path / "bed.wav", 8.0, fade=2.0)
    with wave.open(str(path)) as fh:
        pcm = np.frombuffer(fh.readframes(fh.getnframes()), dtype=np.int16)
    assert abs(pcm[:200]).max() < 400
    assert abs(pcm[-200:]).max() < 400


# -------------------------------------------------------------------- visual

@pytest.mark.parametrize("name", sorted(PALETTES))
def test_palettes_run_dark_to_light(name: str):
    table = lut(name)
    brightness = table.astype(int).sum(axis=1)
    assert (np.diff(brightness) >= 0).all(), "a palette stop goes backwards"
    assert brightness[0] < 60, "the darkest stop is not dark"


def test_field_stays_dark_enough_to_sleep_to():
    f = Field(size=(320, 180), palette="midnight")
    raw = f._raw(120.0)
    assert 0.0 <= raw.min() and raw.max() <= 1.0
    assert raw.mean() < 0.45, "the screen is too bright for hours of viewing"
    assert np.percentile(raw, 99) > 0.4, "no highlight to look at"


def test_field_keeps_changing():
    f = Field(size=(320, 180))
    a, b = f._raw(0.0), f._raw(600.0)
    assert float(np.abs(a - b).mean()) > 0.03, "the field barely moves"


def test_field_size_is_honoured():
    f = Field(size=(640, 360))
    img = f.frame(1.0)
    assert img.size == (640, 360)
    assert img.mode == "RGB"
    assert FIELD[0] < 640, "the field should be computed smaller than output"


def test_motes_move_with_elapsed_time_not_frame_count():
    slow = Field(size=(320, 180), seed=3)
    fast = Field(size=(320, 180), seed=3)
    slow.frame(0.0)
    fast.frame(0.0)
    slow.frame(1.0)                       # one second in one step
    for i in range(1, 11):
        fast.frame(i / 10.0)              # the same second in ten
    assert slow.motes[0].y == pytest.approx(fast.motes[0].y, abs=1e-6)


# --------------------------------------------------------------------- facts

def test_every_fact_still_holds():
    """If a data refresh breaks a claim, this fails before the render does."""
    lines = facts.all_lines(strict=True)
    assert len(lines) == len(facts.FACTS)


def test_facts_read_as_finished_sentences():
    for line in facts.all_lines():
        assert line.text[0].isupper() or line.text[0].isdigit(), line.text
        assert line.text.rstrip().endswith("."), line.text
        assert "  " not in line.text, line.text


def test_facts_are_distinct():
    texts = [l.text for l in facts.all_lines()]
    assert len(set(texts)) == len(texts)


def test_facts_carry_no_administrative_suffixes():
    """`Korea, Rep.` on screen reads as a spreadsheet, not a sentence."""
    for line in facts.all_lines():
        for bad in ("Rep.", "SAR,", "PDR", "Fed. Rep"):
            assert bad not in line.text, line.text


def test_a_broken_relation_stops_the_build(monkeypatch):
    monkeypatch.setattr(facts, "ranked", lambda *a, **k: [(1.0, "Nowhere")] * 12)
    with pytest.raises(facts.Missing):
        facts.military_vs_next_ten()


def test_money_picks_a_readable_tier():
    assert facts.money(831_889_172_091) == "$832 billion"
    assert facts.money(104_554_455) == "$105 million"
    assert facts.money(3.8e12) == "$3.8 trillion"


def test_tidy_adds_articles_only_where_needed():
    assert facts.tidy("Korea, Rep.") == "South Korea"
    assert facts.tidy("United States", article=True) == "the United States"
    assert facts.tidy("Japan", article=True) == "Japan"


# ---------------------------------------------------------------------- plan

def test_cards_wrap_to_a_width_that_fits():
    long = "x" * 200
    card = Card(at=0.0, text=long, wrap=46)
    assert all(len(l) <= 46 for l in card.lines())


def test_cards_never_overlap_each_other():
    cards = fact_cards(3 * 3600)
    for a, b in zip(cards, cards[1:]):
        assert a.at + a.fade * 2 + a.hold <= b.at, "two cards are on screen at once"


def test_cards_fit_inside_the_running_time():
    duration = 600.0
    cards = fact_cards(duration)
    assert cards, "no cards scheduled"
    last = cards[-1]
    assert last.at + last.hold + last.fade * 2 < duration


def test_short_videos_thin_the_pool_rather_than_crowd_it():
    cards = fact_cards(180.0)
    assert len(cards) < len(facts.FACTS)
    for a, b in zip(cards, cards[1:]):
        assert b.at - a.at >= 40.0


def test_plan_ignores_upload_copy_in_the_entry():
    """Plan entries carry a YouTube title and a thumbnail spec too."""
    plan = Plan.from_dict({
        "slug": "x", "title": "T", "duration": 60, "theme": "money",
        "youtube_title": "A Long Title For YouTube",
        "thumb": {"stat": "658x", "line": "L"},
    })
    assert plan.theme == "money" and plan.slug == "x"


def test_plan_round_trips_through_a_dict():
    plan = Plan.from_dict({
        "slug": "x", "title": "T", "duration": 60,
        "cards": [{"at": 5.0, "text": "hello"}],
    })
    assert plan.cards[0].text == "hello"
    assert plan.opening()[0].text == "T"


# ----------------------------------------------------------------- the video

def _ffprobe(path: Path, stream: str, key: str) -> str:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", stream,
         "-show_entries", f"stream={key}", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, check=True)
    return out.stdout.strip()


def test_filtergraph_disables_text_expansion(tmp_path: Path):
    """drawtext treats % as strftime; most of these lines are percentages."""
    plan = Plan(slug="t", title="T", duration=4.0,
                cards=[Card(at=1.0, text="57% of people.", hold=1.0)])
    graph = _filtergraph(plan, tmp_path)
    assert graph.count("expansion=none") == len(plan.opening()) + 1


@pytest.mark.slow
def test_a_percent_sign_survives_the_render(tmp_path: Path):
    plan = Plan(slug="pct", title="100% SURE", duration=4.0,
                cards=[Card(at=1.0, text="3.3% over 65 then, 3.0% now.",
                            hold=1.0, fade=0.4)])
    render(plan, tmp_path, progress_every=1e9)      # raises if ffmpeg warns


@pytest.mark.slow
def test_render_produces_a_playable_1080p_video(tmp_path: Path):
    plan = Plan(slug="t", title="TITLE", subtitle="sub", duration=6.0,
                cards=[Card(at=2.0, text="a verified line.", hold=1.0,
                            fade=0.5)])
    out = render(plan, tmp_path, progress_every=1e9)
    assert out.exists() and out.stat().st_size > 10_000
    assert _ffprobe(out, "v:0", "width") == "1920"
    assert _ffprobe(out, "v:0", "height") == "1080"
    assert _ffprobe(out, "a:0", "sample_rate") == "48000"
    assert float(_ffprobe(out, "v:0", "duration")) == pytest.approx(6.0, abs=0.3)


# ------------------------------------------------------------------ thumbnail

def test_every_planned_thumbnail_number_appears_in_its_video():
    """A thumbnail figure the video never shows is a false promise."""
    import json

    from tools.ambient_thumbs import check

    plan = json.loads(Path("plans/ambient.json").read_text(encoding="utf-8"))
    checked = 0
    for entry in plan["videos"]:
        spec = entry.get("thumb")
        if spec:
            check(spec["stat"], entry.get("theme"))
            checked += 1
    assert checked == len(plan["videos"]), "a planned video has no thumbnail"


def test_thumbnail_number_variants_match_written_out_figures():
    from tools.ambient_thumbs import variants

    assert "797 million" in variants("797M")
    assert "9646" in variants("9,646")
    assert "658" in variants("658x")


def test_a_thumbnail_number_the_facts_do_not_say_is_refused():
    from tools.ambient_thumbs import check

    with pytest.raises(SystemExit):
        check("12345678", "money")


def test_every_planned_video_has_a_distinct_subject():
    """Four three-hour files differing only in palette is the policy risk."""
    import json

    plan = json.loads(Path("plans/ambient.json").read_text(encoding="utf-8"))
    videos = plan["videos"]
    for key in ("slug", "title", "palette", "seed", "youtube_title"):
        values = [v[key] for v in videos]
        assert len(set(values)) == len(values), f"two videos share a {key}"
    assert len({v["duration"] for v in videos}) > 1, "every video is the same length"
    themes = [v.get("theme") for v in videos]
    assert len(set(themes)) == len(themes), "two videos draw the same facts"


def test_thumbnail_is_the_size_youtube_wants(tmp_path: Path):
    from PIL import Image
    path = render_thumb(Thumb("0.72", "BIRTHS PER WOMAN", "3 HOURS"),
                        tmp_path / "t.jpg")
    with Image.open(path) as img:
        assert img.size == THUMB_SIZE


def test_thumbnail_keeps_its_text_inside_the_frame(tmp_path: Path):
    from PIL import Image
    spec = Thumb("1,450,935,791", "A VERY LONG LINE THAT MUST STILL FIT HERE",
                 "DEEP FOCUS")
    path = render_thumb(spec, tmp_path / "t.jpg")
    with Image.open(path) as img:
        arr = np.asarray(img.convert("L"))
    # the accent colour is the brightest thing in the frame; it must not
    # touch an edge, or the fitting loop has failed
    bright = arr > 170
    assert bright.any()
    assert not bright[:, 0].any() and not bright[:, -1].any()
    assert not bright[0, :].any() and not bright[-1, :].any()
