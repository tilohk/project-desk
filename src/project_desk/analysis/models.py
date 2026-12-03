"""Measurements of a recording and the thresholds that turn them into issues (ADR 0011).

Measurements are expensive (they read the whole take) and are stored once per recording.
Issues are cheap and computed on read from the measurements, the thresholds in
``thresholds.toml`` and the reference profiles, so changing a threshold or adding a reference
never needs a re-analysis.
"""

import tomllib
from functools import cache
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

#: Bump when a measurement changes meaning; stored with every analysis.
ANALYSIS_VERSION = 1

#: Frequency bands for the spectral balance, in Hz (lower edge inclusive).
BANDS: dict[str, tuple[float, float]] = {
    "sub": (20, 60),
    "bass": (60, 200),
    "low_mid": (200, 500),
    "mid": (500, 2_000),
    "high_mid": (2_000, 5_000),
    "air": (5_000, 20_000),
}

#: Measurement settings. Changing one changes stored values, so it bumps ANALYSIS_VERSION.
LOW_END_CUTOFF_HZ = 150.0
CORRELATION_WINDOW_S = 0.4
#: Clipped samples closer together than this are one time range.
CLIP_MERGE_S = 0.5
#: Correlation windows quieter than this are stored as ``None`` (not judged).
CORRELATION_GATE_DBFS = -50.0
#: Bands quieter than this (whole take, relative to full scale) count as silent.
SILENCE_DBFS = -70.0

THRESHOLDS_FILE = Path(__file__).parent / "thresholds.toml"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ClipRun(_Model):
    """Clipped samples (at or above 0 dBFS) close together, as one time range."""

    start_s: float
    end_s: float
    samples: int
    peak_dbfs: float


class AudioMeasurements(_Model):
    """Everything the analysis measured on one take. ``None`` means "silent, not measurable"."""

    analysis_version: int = ANALYSIS_VERSION
    duration_s: float
    sample_rate: int

    integrated_lufs: float | None
    short_term_max_lufs: float | None
    loudness_range_lu: float | None
    sample_peak_dbfs: float | None
    true_peak_dbtp: float | None

    clipped_samples: int
    clip_runs: list[ClipRun]

    #: Level of each band relative to the whole spectrum (20 Hz to 20 kHz), in dB.
    bands_db: dict[str, float] | None
    #: Correlation and side-to-mid ratio below the low-end cutoff.
    low_end_correlation: float | None
    low_end_side_to_mid_db: float | None
    #: Overall stereo correlation, and one value per window (``None`` for silent windows).
    correlation: float | None
    correlation_window_s: float
    correlation_windows: list[float | None]


class Thresholds(_Model):
    """``thresholds.toml``. Part of the test set: the synthetic tests run with these values."""

    class Clipping(_Model):
        #: More clipped samples than this is an issue.
        max_clipped_samples: int = Field(ge=0)
        #: True peak above this (and no clipped samples) is an issue.
        max_true_peak_dbtp: float

    class Loudness(_Model):
        target_lufs: float = Field(le=0)
        tolerance_lu: float = Field(gt=0)

    class Bands(_Model):
        #: How far a band may sit above the references before it is an issue.
        low_mid_excess_db: float = Field(gt=0)
        high_mid_excess_db: float = Field(gt=0)

    class LowEnd(_Model):
        min_correlation: float = Field(ge=-1, le=1)
        max_side_to_mid_db: float

    class Phase(_Model):
        #: Windows with a correlation below this count as out of phase.
        max_correlation: float = Field(ge=-1, le=1)
        #: Shorter out-of-phase time ranges are ignored.
        min_duration_s: float = Field(ge=0)

    clipping: Clipping
    loudness: Loudness
    bands: Bands
    low_end: LowEnd
    phase: Phase


def load_thresholds(path: Path = THRESHOLDS_FILE) -> Thresholds:
    with path.open("rb") as file:
        return Thresholds.model_validate(tomllib.load(file))


@cache
def default_thresholds() -> Thresholds:
    return load_thresholds()
