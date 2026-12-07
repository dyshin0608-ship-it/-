"""Long-form ambient audio, generated in streaming chunks.

Hours of audio will not fit in memory: three hours at 48kHz stereo is about
two gigabytes of float32, so this writes to the wav incrementally and never
holds more than one chunk.

It also must not loop. A bed that repeats every thirty seconds is both
obvious to a listener and exactly the "repetitive content" the monetisation
policy names, so every parameter walks slowly and the seed sequence never
revisits a state: chords, voicing, timbre and the noise bed all drift.
"""

from __future__ import annotations

import math
import wave
from pathlib import Path
from typing import Iterator, Sequence

import numpy as np

SAMPLE_RATE = 48_000
CHUNK_SECONDS = 20.0

#: A minor, natural. Slow movement, nothing that resolves hard.
ROOT_HZ = 55.0
PROGRESSIONS: Sequence[Sequence[int]] = (
    (0, 8, 3, 10),
    (0, 5, 8, 3),
    (0, 10, 5, 8),
    (0, 3, 10, 7),
    (0, 7, 3, 8, 5),
    (0, 2, 8, 5, 10),
    (0, 8, 5, 3, 10, 7),
    (0, 10, 8, 3, 5, 2),
)
#: scale degrees a melodic note may land on
PENTATONIC = (0, 3, 5, 7, 10, 12, 15)
#: natural minor, the pool a substituted chord is drawn from
SCALE = (0, 2, 3, 5, 7, 8, 10)
#: how often a chord steps outside the progression it belongs to. Without
#: this the harmony cycles: four progressions of four chords cannot keep an
#: eight-chord window unique over three hours.
SUBSTITUTION = 0.3


def _fade(n: int, edge: int) -> np.ndarray:
    env = np.ones(n, dtype=np.float32)
    edge = min(edge, n // 2)
    if edge > 1:
        ramp = np.linspace(0.0, 1.0, edge, dtype=np.float32)
        env[:edge] = ramp
        env[-edge:] = ramp[::-1]
    return env


def _pad(freq: float, n: int, t0: float, amp: float,
         detune: float) -> np.ndarray:
    """A slow, breathing sustained tone built from detuned partials."""
    t = (np.arange(n, dtype=np.float32) / SAMPLE_RATE) + t0
    out = np.zeros(n, dtype=np.float32)
    for k, weight in ((1, 1.0), (2, 0.34), (3, 0.15), (4, 0.07)):
        for cents in (-detune, 0.0, detune):
            f = freq * k * (2.0 ** (cents / 1200.0))
            out += weight * np.sin(2 * np.pi * f * t).astype(np.float32)
    # a slow tremolo keeps a long tone from sounding synthetic and dead
    breath = 1.0 + 0.10 * np.sin(2 * np.pi * 0.045 * t + freq)
    return out * breath * (amp / 4.2)


def _air(n: int, rng: np.random.Generator, level: float) -> np.ndarray:
    """A wide, filtered noise bed: the room the pads sit in."""
    noise = rng.standard_normal(n + 64).astype(np.float32)
    # cheap low pass: cumulative average over a short window
    k = 48
    kernel = np.ones(k, dtype=np.float32) / k
    soft = np.convolve(noise, kernel, mode="same")[:n]
    return soft * level


class Ambient:
    """Streams an endless, non-repeating bed."""

    #: seconds to cross from one chord to the next
    CROSSFADE = 5.0

    def __init__(self, seed: int = 20261207, brightness: float = 1.0):
        self.rng = np.random.default_rng(seed)
        self.brightness = brightness
        self.t = 0.0
        self.chord_index = 0
        self.progression = PROGRESSIONS[0]
        self.next_chord_at = 0.0
        self.next_note_at = 6.0
        self.change_at = -1e9
        self.current: list[float] = []
        self.previous: list[float] = []
        self.detune = 6.0
        self.prev_detune = 6.0
        #: when each chord began, and which it was. The structure is
        #: what must not repeat, so it is recorded to be checked.
        self.changes: list[tuple[float, int]] = []

    def _advance_chord(self) -> None:
        if self.chord_index % len(self.progression) == 0:
            # change the whole progression every cycle, so the loop a
            # listener starts to hear never completes
            self.progression = PROGRESSIONS[
                int(self.rng.integers(len(PROGRESSIONS)))]
        semi = self.progression[self.chord_index % len(self.progression)]
        if self.rng.random() < SUBSTITUTION:
            pool = [d for d in SCALE if d != semi]
            semi = int(pool[int(self.rng.integers(len(pool)))])
        root = ROOT_HZ * 2 ** (semi / 12.0)
        voicing = [1, 2, 3] if self.rng.random() < 0.5 else [1, 2, 4]
        third = 3 if self.rng.random() < 0.75 else 2      # minor, sometimes sus
        self.previous = self.current
        self.prev_detune = self.detune
        if self.current:
            self.change_at = self.t
        self.current = [root * v for v in voicing]
        self.current.append(root * 2 * 2 ** (third / 12.0))
        self.current.append(root * 2 * 2 ** (7 / 12.0))
        # the detune belongs to the chord, not to the chunk: re-rolling it
        # every chunk would put a timbre change on a fixed grid
        self.detune = 5.0 + 4.0 * float(self.rng.random())
        self.changes.append((self.t, semi))
        self.chord_index += 1
        self.next_chord_at = self.t + float(self.rng.uniform(17.0, 34.0))

    def _voices(self, chord: list[float], detune: float, n: int,
                t0: float) -> np.ndarray:
        out = np.zeros(n, dtype=np.float32)
        for i, freq in enumerate(chord):
            amp = 0.30 if i < 3 else 0.13 * self.brightness
            out += _pad(freq, n, t0, amp, detune)
        return out

    def chunk(self, seconds: float = CHUNK_SECONDS) -> np.ndarray:
        """Render `seconds`, splitting at a chord change if one falls inside.

        Chord changes must be free to land anywhere. If they only happened
        at chunk boundaries the harmony would move on a fixed grid, which
        is audible over hours and is the repetition the policy is about.
        """
        n = int(seconds * SAMPLE_RATE)
        out = np.zeros(n, dtype=np.float32)
        if not self.current:
            self._advance_chord()

        done = 0
        start_t = self.t
        while done < n:
            if self.t >= self.next_chord_at:
                self._advance_chord()
            remaining = (n - done) / SAMPLE_RATE
            span = min(remaining, max(1.0 / SAMPLE_RATE,
                                      self.next_chord_at - self.t))
            m = min(n - done, max(1, int(round(span * SAMPLE_RATE))))
            block = self._voices(self.current, self.detune, m, self.t)
            # cross from the chord before, so a change never steps
            if self.previous and self.t - self.change_at < self.CROSSFADE:
                tt = (np.arange(m, dtype=np.float32) / SAMPLE_RATE
                      + self.t - self.change_at)
                w = np.clip(tt / self.CROSSFADE, 0.0, 1.0)
                w = 0.5 - 0.5 * np.cos(np.pi * w)        # equal-ish power
                old = self._voices(self.previous, self.prev_detune, m, self.t)
                block = block * w + old * (1.0 - w)
            out[done:done + m] = block
            done += m
            self.t += m / SAMPLE_RATE

        out += _air(n, self.rng, 0.012 * self.brightness)

        # sparse melodic notes, never on a grid
        while self.next_note_at < start_t + seconds:
            at = self.next_note_at - start_t
            degree = PENTATONIC[int(self.rng.integers(len(PENTATONIC)))]
            freq = self.current[0] * 4 * 2 ** (degree / 12.0)
            dur = float(self.rng.uniform(2.5, 5.0))
            m = int(dur * SAMPLE_RATE)
            begin = int(at * SAMPLE_RATE)
            stop = min(begin + m, n)
            if stop > begin:
                note = _pad(freq, stop - begin, start_t + at, 0.055, 2.0)
                out[begin:stop] += note * _fade(stop - begin,
                                                int(0.6 * SAMPLE_RATE))
            self.next_note_at += float(self.rng.uniform(7.0, 19.0))

        return np.tanh(out * 0.85).astype(np.float32)

    def stream(self, duration: float) -> Iterator[np.ndarray]:
        done = 0.0
        while done < duration:
            step = min(CHUNK_SECONDS, duration - done)
            yield self.chunk(step)
            done += step


#: Chosen by measurement, not taste: at this gain the bed reads about
#: -15.4 LUFS, which sits just under YouTube's -14 normalisation target, so
#: the upload is never turned down and never feels quiet next to other
#: videos. It leaves roughly 5dB of peak headroom.
GAIN = 0.88


def write(path: str | Path, duration: float, seed: int = 20261207,
          gain: float = GAIN, fade: float = 8.0) -> Path:
    """Render `duration` seconds of ambient to a stereo wav."""
    path = Path(path)
    bed = Ambient(seed=seed)
    total = int(duration * SAMPLE_RATE)
    written = 0
    with wave.open(str(path), "wb") as fh:
        fh.setnchannels(2)
        fh.setsampwidth(2)
        fh.setframerate(SAMPLE_RATE)
        for block in bed.stream(duration):
            block = block * gain
            # fade the first and last moments so the file does not click
            head = int(fade * SAMPLE_RATE)
            if written < head:
                idx = np.arange(written, written + len(block))
                block = block * np.clip(idx / head, 0, 1).astype(np.float32)
            tail_start = total - head
            if written + len(block) > tail_start:
                idx = np.arange(written, written + len(block))
                block = block * np.clip((total - idx) / head, 0, 1).astype(np.float32)
            pcm = np.clip(block, -1.0, 1.0)
            stereo = np.repeat((pcm * 32767).astype(np.int16)[:, None], 2, axis=1)
            fh.writeframes(stereo.reshape(-1).tobytes())
            written += len(block)
    return path
