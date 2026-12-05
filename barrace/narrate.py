"""Spoken narration, synthesised locally and placed on the timeline.

The script already knows what to say and when. This turns those lines into
audio with Piper -- an open-source model running in this container, so there
is no API key, no per-video cost and nothing sent anywhere -- and lays each
line at its timestamp.

The music bed has to get out of the way while someone is talking, so the
speech also produces a ducking envelope the caller applies to the bed. Without
it the two fight and neither is clear.
"""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional, Sequence, Tuple

import numpy as np

from visrace.audio import SAMPLE_RATE

ROOT = Path(__file__).resolve().parent.parent
VOICES = ROOT / "voices"
DEFAULT_VOICE = "en_US-lessac-medium"

_voice_cache = {}


def available(name: str = DEFAULT_VOICE) -> bool:
    return (VOICES / f"{name}.onnx").exists()


def _load(name: str):
    if name not in _voice_cache:
        from piper import PiperVoice
        _voice_cache[name] = PiperVoice.load(
            str(VOICES / f"{name}.onnx"),
            config_path=str(VOICES / f"{name}.onnx.json"))
    return _voice_cache[name]


def say(text: str, name: str = DEFAULT_VOICE) -> Tuple[np.ndarray, int]:
    """One line as float32 mono, at the model's own rate."""
    chunks = list(_load(name).synthesize(text))
    if not chunks:
        return np.zeros(0, dtype=np.float32), SAMPLE_RATE
    rate = chunks[0].sample_rate
    pcm = np.concatenate([np.frombuffer(c.audio_int16_bytes, dtype=np.int16)
                          for c in chunks])
    return (pcm.astype(np.float32) / 32768.0), rate


def _resample(audio: np.ndarray, src: int, dst: int) -> np.ndarray:
    if src == dst or audio.size == 0:
        return audio
    n = int(round(len(audio) * dst / src))
    return np.interp(np.linspace(0, len(audio) - 1, n),
                     np.arange(len(audio)), audio).astype(np.float32)


def build_track(lines: Sequence, duration: float, gain: float = 0.92,
                name: str = DEFAULT_VOICE,
                duck: float = 0.26) -> Tuple[np.ndarray, np.ndarray]:
    """Narration laid on the timeline, plus the bed's ducking envelope.

    Returns (speech, bed_gain). Both are `duration` seconds at the project
    sample rate; multiply the music bed by bed_gain before mixing.
    """
    n = int(duration * SAMPLE_RATE) + SAMPLE_RATE
    speech = np.zeros(n, dtype=np.float32)
    busy = np.zeros(n, dtype=np.float32)

    for line in lines:
        audio, rate = say(line.text, name)
        audio = _resample(audio, rate, SAMPLE_RATE) * gain
        start = int(line.at * SAMPLE_RATE)
        end = min(start + len(audio), n)
        if start >= n or end <= start:
            continue
        speech[start:end] += audio[: end - start]
        busy[start:end] = 1.0

    # widen and soften the duck so the bed dips before a line and lifts after
    pad = int(0.18 * SAMPLE_RATE)
    if pad:
        kernel = np.ones(pad, dtype=np.float32) / pad
        busy = np.convolve(busy, kernel, mode="same")
        busy = np.clip(np.convolve(busy, kernel, mode="same") * 2.2, 0.0, 1.0)
    bed_gain = 1.0 - (1.0 - duck) * busy
    return speech[: int(duration * SAMPLE_RATE)], bed_gain[: int(duration * SAMPLE_RATE)]
