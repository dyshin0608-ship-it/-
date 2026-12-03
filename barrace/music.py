"""A generated music bed.

The first cut of these videos had almost no sound: a tick each year and a note
on each overtake. Shown blind to someone who did not know whose video it was,
the verdict was "boring", and near-silence over a slow chart is most of the
reason. A driving loop under the data changes how long the same footage holds
someone.

Everything here is synthesised from numpy, like the rest of the pipeline, so
there is still no licensed audio anywhere in the output and nothing for
Content ID to match.
"""

from __future__ import annotations

import numpy as np

from visrace.audio import SAMPLE_RATE

#: A minor, natural: the bed has to sit under anything without clashing.
ROOT_HZ = 55.0                        # A1
MINOR_PENTATONIC = (0, 3, 5, 7, 10)
#: i - VI - III - VII, the standard driving-minor loop
PROGRESSION = (0, 8, 3, 10)


def _env(n: int, attack: int, release: int) -> np.ndarray:
    e = np.ones(n, dtype=np.float32)
    a = min(attack, n)
    r = min(release, n - a) if n > a else 0
    if a:
        e[:a] = np.linspace(0.0, 1.0, a, dtype=np.float32)
    if r:
        e[n - r:] = np.linspace(1.0, 0.0, r, dtype=np.float32)
    return e


def _kick(dur: float = 0.11) -> np.ndarray:
    n = int(dur * SAMPLE_RATE)
    t = np.arange(n, dtype=np.float32) / SAMPLE_RATE
    sweep = 120.0 * np.exp(-t * 32.0) + 48.0          # pitch drop = the thump
    phase = 2 * np.pi * np.cumsum(sweep) / SAMPLE_RATE
    return (np.sin(phase) * np.exp(-t * 15.0) * 0.9).astype(np.float32)


def _hat(dur: float = 0.035) -> np.ndarray:
    n = int(dur * SAMPLE_RATE)
    rng = np.random.default_rng(7)
    noise = rng.standard_normal(n).astype(np.float32)
    noise = np.diff(noise, prepend=noise[:1])          # crude high pass
    t = np.arange(n, dtype=np.float32) / SAMPLE_RATE
    return noise * np.exp(-t * 110.0) * 0.16


def _tone(freq: float, dur: float, amp: float, harmonics=(1.0, 0.5, 0.25),
          attack: float = 0.004, release: float = 0.05) -> np.ndarray:
    n = int(dur * SAMPLE_RATE)
    if n <= 0:
        return np.zeros(0, dtype=np.float32)
    t = np.arange(n, dtype=np.float32) / SAMPLE_RATE
    wave = np.zeros(n, dtype=np.float32)
    for k, weight in enumerate(harmonics, start=1):
        wave += weight * np.sin(2 * np.pi * freq * k * t)
    env = _env(n, int(attack * SAMPLE_RATE), int(release * SAMPLE_RATE))
    return (wave / sum(harmonics) * env * amp).astype(np.float32)


def bed(duration: float, bpm: float = 122.0, gain: float = 0.5,
        build: bool = True) -> np.ndarray:
    """A loop for `duration` seconds that thickens as the race goes on."""
    total = int(duration * SAMPLE_RATE)
    out = np.zeros(total + SAMPLE_RATE, dtype=np.float32)
    beat = 60.0 / bpm
    kick, hat = _kick(), _hat()

    def put(buf: np.ndarray, at: float, level: float = 1.0) -> None:
        start = int(at * SAMPLE_RATE)
        end = min(start + len(buf), len(out))
        if 0 <= start < len(out) and end > start:
            out[start:end] += buf[: end - start] * level

    steps = int(duration / (beat / 4)) + 1            # sixteenths
    for i in range(steps):
        at = i * beat / 4
        if at > duration:
            break
        progress = at / max(duration, 0.001)
        # the arrangement opens sparse and fills in, so the end feels like
        # somewhere the video arrived rather than where it started
        thickness = 1.0 if not build else min(1.0, 0.25 + progress * 1.1)
        bar, step = divmod(i, 16)
        semi = PROGRESSION[bar % len(PROGRESSION)]
        root = ROOT_HZ * 2 ** (semi / 12.0)

        if step % 8 == 0:
            put(kick, at, 1.0)
        elif step % 8 == 4 and thickness > 0.45:
            put(kick, at, 0.75)
        if step % 2 == 0 and thickness > 0.35:
            put(hat, at, 0.6 + 0.4 * thickness)
        if step % 4 == 0:
            put(_tone(root, beat * 0.9, 0.22, (1.0, 0.45, 0.2)), at)
        if thickness > 0.6:
            degree = MINOR_PENTATONIC[(i * 3) % len(MINOR_PENTATONIC)]
            freq = root * 8 * 2 ** (degree / 12.0)
            put(_tone(freq, beat / 4 * 0.8, 0.085 * thickness,
                      (1.0, 0.3), release=0.03), at)

    return (out[:total] * gain).astype(np.float32)
