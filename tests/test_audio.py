"""The soundtrack is generated, so its safety properties are testable."""

import math
import wave

import numpy as np

from visrace.audio import (SAMPLE_RATE, Mixer, pick_voices, value_to_hz)


def test_pitch_rises_with_value_and_stays_in_band():
    freqs = [value_to_hz(i / 50) for i in range(51)]
    assert freqs == sorted(freqs), "a sorted array must sound like a rising scale"
    assert 150 < min(freqs) and max(freqs) < 2000


def test_pitch_clamps_outside_the_unit_range():
    assert value_to_hz(-5.0) == value_to_hz(0.0)
    assert value_to_hz(5.0) == value_to_hz(1.0)


def test_mix_never_clips_and_is_finite():
    m = Mixer(3.0)
    for i in range(600):                       # deliberately overdriven
        m.add(i * 0.004, value_to_hz((i % 50) / 50), "swap")
    out = m.render()
    assert np.isfinite(out).all()
    assert float(np.max(np.abs(out))) <= 0.8915


def test_mixer_ignores_events_past_the_end():
    m = Mixer(1.0)
    m.add(900.0, 440.0, "cmp")                 # far beyond the buffer
    assert float(np.max(np.abs(m.render()))) == 0.0


def test_written_wav_is_stereo_48k_and_the_right_length(tmp_path):
    m = Mixer(2.0)
    m.add(0.5, 440.0, "swap")
    path = m.write(str(tmp_path / "t.wav"))
    with wave.open(path) as fh:
        assert fh.getnchannels() == 2
        assert fh.getframerate() == SAMPLE_RATE
        assert fh.getsampwidth() == 2
        assert math.isclose(fh.getnframes() / SAMPLE_RATE, 3.0, abs_tol=0.01)


def test_voice_priority_keeps_the_loudest_events():
    evs = [("cmp", 1, 2), ("swap", 3, 4), ("cmp", 5, 6), ("set", 7, 8)]
    kept = pick_voices(evs, 2)
    assert {e[0] for e in kept} == {"swap", "set"}
    assert pick_voices(evs, 10) == evs


def test_chime_lands_inside_the_buffer():
    m = Mixer(2.0)
    m.add_chime(1.9)
    assert float(np.max(np.abs(m.render()))) > 0.0
