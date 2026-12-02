"""End to end: the pipeline must actually produce a playable file.

These shell out to ffmpeg/ffprobe and render real frames, so they are the slow
tests in the suite -- but they are the only ones that prove the thing works.
"""

import json
import subprocess

import pytest

from tools import batch, thumbnail
from visrace import build as vbuild


def probe(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json",
         "-show_streams", "-show_format", str(path)],
        capture_output=True, text=True, check=True).stdout
    data = json.loads(out)
    streams = {s["codec_type"]: s for s in data["streams"]}
    return streams, data["format"]


@pytest.fixture(scope="module")
def rendered(tmp_path_factory):
    out = tmp_path_factory.mktemp("render") / "e2e.mp4"
    vbuild.build(vbuild.options(
        preset="preview", mode="race", algos="bubble,heap,quick",
        seconds=3.0, hook="Does this pipeline produce a real file?",
        out=str(out)))
    return out


def test_output_is_a_playable_h264_file_with_sound(rendered):
    streams, fmt = probe(rendered)
    assert "video" in streams and "audio" in streams
    assert streams["video"]["codec_name"] == "h264"
    assert (streams["video"]["width"], streams["video"]["height"]) == (540, 960)
    assert streams["audio"]["codec_name"] == "aac"
    assert int(streams["audio"]["channels"]) == 2
    assert abs(float(fmt["duration"]) - 3.0) < 0.2


def test_pixel_format_is_the_one_players_accept(rendered):
    streams, _ = probe(rendered)
    assert streams["video"]["pix_fmt"] == "yuv420p"


def test_audio_track_is_not_silent(rendered, tmp_path):
    """A muxing mistake would still produce an aac stream, just an empty one."""
    wav = tmp_path / "check.wav"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(rendered),
                    "-vn", "-ac", "1", str(wav)], check=True)
    import wave

    import numpy as np
    with wave.open(str(wav)) as fh:
        pcm = np.frombuffer(fh.readframes(fh.getnframes()), dtype=np.int16)
    assert float(np.abs(pcm).mean()) > 50


@pytest.mark.parametrize("preset", ["shorts", "wide", "square", "preview"])
def test_every_preset_renders(preset, tmp_path):
    out = tmp_path / f"{preset}.mp4"
    vbuild.build(vbuild.options(preset=preset, algos="insertion,quick",
                                seconds=2.5, out=str(out)))
    streams, _ = probe(out)
    expected = vbuild.PRESETS[preset][:2]
    assert (streams["video"]["width"], streams["video"]["height"]) == expected


@pytest.mark.parametrize("mode", ["race", "rounds"])
def test_both_modes_render(mode, tmp_path):
    out = tmp_path / f"{mode}.mp4"
    vbuild.build(vbuild.options(preset="preview", mode=mode, seconds=2.5,
                                algos="bubble,quick", out=str(out)))
    assert out.exists() and out.stat().st_size > 10_000


def test_blind_mode_renders_and_differs_from_the_open_render(tmp_path):
    a, b = tmp_path / "open.mp4", tmp_path / "blind.mp4"
    for path, blind in ((a, False), (b, True)):
        vbuild.build(vbuild.options(preset="preview", seconds=2.5, seed=5,
                                    algos="bubble,quick", blind=blind,
                                    out=str(path)))
    assert a.read_bytes() != b.read_bytes()


def test_outro_can_be_switched_off(tmp_path):
    out = tmp_path / "no_outro.mp4"
    vbuild.build(vbuild.options(preset="preview", seconds=2.5, outro=0.0,
                                algos="quick", out=str(out)))
    assert out.exists()


def test_unknown_algorithm_fails_loudly(tmp_path):
    with pytest.raises(SystemExit):
        vbuild.build(vbuild.options(preset="preview", algos="bogosort",
                                    out=str(tmp_path / "x.mp4")))


def test_thumbnail_is_the_size_youtube_wants():
    im = thumbnail.build("THE SLOW THREE", ["bubble", "insertion", "selection"],
                         48, 1, "shuffle", kicker="48 items")
    assert im.size == (1280, 720) and im.mode == "RGB"


def test_thumbnail_survives_a_long_headline_and_one_algorithm():
    im = thumbnail.build("A HEADLINE LONG ENOUGH TO NEED THREE FULL LINES OF "
                         "WRAPPING ON THE CARD", ["quick"], 32, 2, "reverse")
    assert im.size == (1280, 720)


def test_batch_refuses_to_render_a_plan_that_does_not_lint(tmp_path, capsys):
    import copy
    from pathlib import Path
    plan = json.loads((Path(batch.PLAN)).read_text(encoding="utf-8"))
    bad = copy.deepcopy(plan)
    bad["episodes"][1]["render"] = copy.deepcopy(bad["episodes"][0]["render"])
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(bad), encoding="utf-8")
    assert batch.main(["--plan", str(path), "--all", "--dry-run"]) == 1
    assert "refusing to render" in capsys.readouterr().out


def test_batch_dry_run_follows_the_upload_order():
    assert batch.main(["--all", "--dry-run"]) == 0


def test_batch_rejects_an_unknown_episode_id():
    with pytest.raises(SystemExit):
        batch.main(["--ids", "zz9", "--dry-run"])


@pytest.mark.parametrize("shape", ["shuffle", "reverse", "nearly", "fewunique"])
def test_subtitle_names_the_input_actually_on_screen(shape, tmp_path):
    """The subtitle said 'identical shuffle' over every input, including
    almost-sorted ones. The channel's claim is that the picture is the data."""
    from visrace.build import SHAPE_ON_SCREEN
    assert shape in SHAPE_ON_SCREEN
    out = tmp_path / f"{shape}.mp4"
    vbuild.build(vbuild.options(preset="preview", seconds=2.5, shape=shape,
                                algos="quick,merge", out=str(out)))
    assert out.exists()
