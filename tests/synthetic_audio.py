"""Synthetic test signals with known problems (PLAN §8), and takes written like audio_monitor.

Every generator returns float64 stereo of shape (frames, 2). Nothing here is real audio.
"""

import json
import struct
import uuid
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import numpy.typing as npt

Audio = npt.NDArray[np.float64]
RATE = 48_000


def db(value: float) -> float:
    return float(10 ** (value / 20))


def seconds(value: float, rate: int = RATE) -> int:
    return round(value * rate)


def sine(
    level_db: float, duration: float, freq: float = 1000.0, *, rate: int = RATE, phase: float = 0.0
) -> Audio:
    t = np.arange(seconds(duration, rate)) / rate
    v = db(level_db) * np.sin(2 * np.pi * freq * t + phase)
    return np.stack([v, v], axis=1)


def silence(duration: float, rate: int = RATE) -> Audio:
    return np.zeros((seconds(duration, rate), 2))


def noise(
    duration: float, level_db: float = -20.0, *, seed: int = 1, rate: int = RATE, mono: bool = True
) -> Audio:
    """White noise with the given RMS. ``mono`` makes both channels identical."""
    rng = np.random.default_rng(seed)
    frames = seconds(duration, rate)
    left = rng.normal(0, db(level_db), frames)
    right = left if mono else rng.normal(0, db(level_db), frames)
    return np.stack([left, right], axis=1)


def band_boost(audio: Audio, low: float, high: float, gain_db: float, rate: int = RATE) -> Audio:
    """Scale exactly the FFT bins in [low, high) by ``gain_db``: a known, brick-wall boost."""
    spectrum = np.fft.rfft(audio, axis=0)
    freqs = np.fft.rfftfreq(len(audio), 1 / rate)
    spectrum[(freqs >= low) & (freqs < high)] *= db(gain_db)
    return np.asarray(np.fft.irfft(spectrum, n=len(audio), axis=0))


def write_take(
    inbox: Path,
    audio: Audio,
    *,
    rate: int = RATE,
    started_at: datetime | None = None,
    suffix: str = "",
) -> Path:
    """Write ``take-….wav`` and ``take-….json`` as audio_monitor does; return the JSON path."""
    started_at = started_at or datetime(2026, 12, 1, 14, 32, 10, tzinfo=UTC)
    stem = f"take-{started_at.astimezone(UTC):%Y-%m-%dT%H%M%SZ}{suffix}"
    frames = len(audio)
    data = audio.astype("<f4").tobytes()
    fmt = struct.pack("<HHIIHH", 3, 2, rate, rate * 8, 8, 32) + b"\0\0"
    body = (
        b"WAVE"
        + b"fmt "
        + struct.pack("<I", len(fmt))
        + fmt
        + b"fact"
        + struct.pack("<I", 4)
        + struct.pack("<I", frames)
        + b"data"
        + struct.pack("<I", len(data))
        + data
    )
    (inbox / f"{stem}.wav").write_bytes(b"RIFF" + struct.pack("<I", len(body)) + body)
    sidecar = {
        "schema_version": 1,
        "take_id": str(uuid.uuid4()),
        "source": "ableton",
        "started_at": started_at.isoformat(),
        "duration_s": frames / rate,
        "sample_rate": rate,
        "channels": 2,
        "format": "wav-f32",
        "audio_file": f"{stem}.wav",
        "frames": frames,
        "dropped_frames": 0,
        "live_metrics": {"integrated_lufs": None, "max_sample_peak_db": None, "clip_events": []},
        "app_version": "0.2.0",
    }
    path = inbox / f"{stem}.json"
    path.write_text(json.dumps(sidecar))
    return path
