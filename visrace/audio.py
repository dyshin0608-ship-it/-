"""Procedural audio.

Every sound in the finished video is synthesised here from the algorithm's own
event stream.  Nothing is sampled, licensed or downloaded, so there is no
Content ID surface at all: no "royalty-free" track to be claimed later, and no
third-party library whose terms could change.

Pitch maps the value being touched, so a sorted array literally sounds like a
rising scale -- the audio is a second encoding of the same data the bars show.
"""

from __future__ import annotations

import wave
from typing import Iterable, Sequence, Tuple

import numpy as np

SAMPLE_RATE = 48_000

#: minor pentatonic degrees, in semitones -- any subset sounds consonant, so a
#: random array never produces a dissonant cluster.
_PENTATONIC = (0, 3, 5, 7, 10)
_ROOT_HZ = 196.00          # G3


def value_to_hz(fraction: float, octaves: int = 3) -> float:
    """Quantise a normalised value onto a pentatonic scale."""
    fraction = max(0.0, min(1.0, fraction))
    steps = len(_PENTATONIC) * octaves
    idx = min(int(fraction * steps), steps - 1)
    semitone = _PENTATONIC[idx % len(_PENTATONIC)] + 12 * (idx // len(_PENTATONIC))
    return _ROOT_HZ * (2.0 ** (semitone / 12.0))


def _pluck(freq: float, dur: float, amp: float) -> np.ndarray:
    """One short plucked tone: three harmonics under an exponential decay."""
    n = int(dur * SAMPLE_RATE)
    if n <= 0:
        return np.zeros(0, dtype=np.float32)
    t = np.arange(n, dtype=np.float32) / SAMPLE_RATE
    wave_ = (
        np.sin(2 * np.pi * freq * t)
        + 0.30 * np.sin(2 * np.pi * 2 * freq * t)
        + 0.12 * np.sin(2 * np.pi * 3 * freq * t)
    )
    # 3 ms attack stops the click, exponential tail keeps it percussive
    attack = int(0.003 * SAMPLE_RATE)
    env = np.exp(-t * (5.0 / dur)).astype(np.float32)
    if attack > 1:
        env[:attack] *= np.linspace(0.0, 1.0, attack, dtype=np.float32)
    return (wave_ * env * amp).astype(np.float32)


#: per event kind: (amplitude, duration seconds, priority)
VOICE = {
    "cmp": (0.22, 0.055, 0),
    "set": (0.46, 0.085, 1),
    "swap": (0.58, 0.095, 2),
}


class Mixer:
    """Accumulates tones onto a stereo bed at sample-accurate offsets."""

    def __init__(self, duration: float):
        self.n = int(duration * SAMPLE_RATE) + SAMPLE_RATE  # +1s tail
        self.buf = np.zeros(self.n, dtype=np.float32)

    def add(self, at: float, freq: float, kind: str, gain: float = 1.0) -> None:
        amp, dur, _ = VOICE[kind]
        tone = _pluck(freq, dur, amp * gain)
        start = int(at * SAMPLE_RATE)
        end = min(start + len(tone), self.n)
        if start >= self.n or end <= start:
            return
        self.buf[start:end] += tone[: end - start]

    def add_chime(self, at: float, degrees: Sequence[int] = (0, 7, 12, 19),
                  gain: float = 0.5) -> None:
        """A short arpeggio, used when a panel finishes."""
        for k, semi in enumerate(degrees):
            freq = _ROOT_HZ * 2 * (2.0 ** (semi / 12.0))
            tone = _pluck(freq, 0.6, 0.42 * gain)
            start = int((at + k * 0.075) * SAMPLE_RATE)
            end = min(start + len(tone), self.n)
            if start < self.n and end > start:
                self.buf[start:end] += tone[: end - start]

    def render(self) -> np.ndarray:
        """Soft-limit, then normalise to -1 dBFS."""
        out = np.tanh(self.buf * 0.8)          # gentle saturation, no hard clip
        peak = float(np.max(np.abs(out))) or 1.0
        out = out / peak * 0.891               # -1 dBFS
        return out

    def write(self, path: str) -> str:
        out = self.render()
        pcm = (out * 32767.0).astype(np.int16)
        stereo = np.repeat(pcm[:, None], 2, axis=1).reshape(-1)
        with wave.open(path, "wb") as fh:
            fh.setnchannels(2)
            fh.setsampwidth(2)
            fh.setframerate(SAMPLE_RATE)
            fh.writeframes(stereo.tobytes())
        return path


def pick_voices(events: Iterable[Tuple], limit: int) -> list[Tuple]:
    """Keep the most salient events in a frame: swaps and writes beat compares."""
    evs = list(events)
    if len(evs) <= limit:
        return evs
    evs.sort(key=lambda e: VOICE[e[0]][2], reverse=True)
    return evs[:limit]
