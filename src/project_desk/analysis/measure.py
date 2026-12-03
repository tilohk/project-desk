"""Measures a take in one streaming pass, chunk by chunk.

A 30-minute take is about 690 MB of float samples, so nothing holds the whole take in memory:
the WAV is memory-mapped and every measurement keeps its own state between chunks (filter
states, partial blocks, the overlap for true peak). ``tests/test_analysis.py`` checks that the
chunk size does not change any result.

- Loudness: ITU-R BS.1770-4 / EBU R128 (integrated, short-term max) and EBU Tech 3342 (LRA).
- True peak: 4x oversampling (BS.1770-4 Annex 2).
- Spectral balance: averaged power spectrum of the mid signal over non-silent frames.
- Stereo: correlation overall, per window, and below the low-end cutoff.
"""

import math
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import numpy.typing as npt
from scipy import signal

from project_desk.analysis.models import (
    BANDS,
    CLIP_MERGE_S,
    CORRELATION_GATE_DBFS,
    CORRELATION_WINDOW_S,
    LOW_END_CUTOFF_HZ,
    SILENCE_DBFS,
    AudioMeasurements,
    ClipRun,
)
from project_desk.takes.wav import read_wav_info

Audio = npt.NDArray[np.float64]  # shape (frames, 2)

CHUNK_FRAMES = 1 << 18
MAX_CLIP_RUNS = 500
FFT_SIZE = 8192
TRUE_PEAK_OVERSAMPLING = 4
#: Input samples kept on each side of a chunk so the oversampling filter has context.
TRUE_PEAK_CONTEXT = 32


def _db(power: float) -> float:
    return 10 * math.log10(power)


def _lufs(energy: float) -> float:
    return -0.691 + 10 * math.log10(energy)


def k_weighting(rate: float) -> list[tuple[npt.NDArray[np.float64], npt.NDArray[np.float64]]]:
    """The two K-weighting biquads for any sample rate (same derivation as libebur128)."""
    f0, q, gain = 1681.974450955533, 0.7071752369554196, 3.999843853973347
    k = math.tan(math.pi * f0 / rate)
    vh = 10 ** (gain / 20)
    vb = vh**0.4996667741545416
    a0 = 1 + k / q + k * k
    shelf = (
        np.array(
            [(vh + vb * k / q + k * k) / a0, 2 * (k * k - vh) / a0, (vh - vb * k / q + k * k) / a0]
        ),
        np.array([1.0, 2 * (k * k - 1) / a0, (1 - k / q + k * k) / a0]),
    )
    f0, q = 38.13547087602444, 0.5003270373238773
    k = math.tan(math.pi * f0 / rate)
    a0 = 1 + k / q + k * k
    highpass = (
        np.array([1.0, -2.0, 1.0]),
        np.array([1.0, 2 * (k * k - 1) / a0, (1 - k / q + k * k) / a0]),
    )
    return [shelf, highpass]


class _Loudness:
    """100 ms hop energies; momentary blocks are 4 hops, short-term windows 30 hops."""

    def __init__(self, rate: int) -> None:
        self.filters = k_weighting(rate)
        self.states = [np.zeros((2, 2)) for _ in self.filters]
        self.hop = round(rate / 10)
        self.carry = np.zeros(0)
        self.hops: list[float] = []

    def add(self, audio: Audio) -> None:
        y = audio
        for i, (b, a) in enumerate(self.filters):
            y, self.states[i] = signal.lfilter(b, a, y, axis=0, zi=self.states[i])
        energy = np.concatenate([self.carry, (y * y).sum(axis=1)])
        whole = len(energy) // self.hop * self.hop
        self.hops.extend(energy[:whole].reshape(-1, self.hop).mean(axis=1).tolist())
        self.carry = energy[whole:]

    def result(self) -> tuple[float | None, float | None, float | None]:
        hops = np.array(self.hops)
        if len(hops) < 4:
            return None, None, None
        momentary = np.convolve(hops, np.ones(4) / 4, mode="valid")
        integrated = _gated_mean(momentary, relative_lu=-10)
        window = min(30, len(hops))
        short_term = np.convolve(hops, np.ones(window) / window, mode="valid")
        audible = short_term[short_term > 0]
        st_max = _lufs(float(audible.max())) if len(audible) else None
        return integrated, st_max, _loudness_range(short_term)


def _gated_mean(blocks: npt.NDArray[np.float64], relative_lu: float) -> float | None:
    """Mean loudness after the absolute (-70 LUFS) and relative gates."""
    loud = blocks[blocks > 10 ** ((-70 + 0.691) / 10)]
    if len(loud) == 0:
        return None
    gate = _lufs(float(loud.mean())) + relative_lu
    kept = loud[loud > 10 ** ((gate + 0.691) / 10)]
    return _lufs(float(kept.mean()))


def _loudness_range(short_term: npt.NDArray[np.float64]) -> float | None:
    """EBU Tech 3342: 10th to 95th percentile of gated short-term loudness."""
    loud = short_term[short_term > 10 ** ((-70 + 0.691) / 10)]
    if len(loud) == 0:
        return None
    gate = _lufs(float(loud.mean())) - 20
    kept = loud[loud > 10 ** ((gate + 0.691) / 10)]
    values = -0.691 + 10 * np.log10(kept)
    low, high = np.percentile(values, [10, 95])
    return float(high - low)


class _TruePeak:
    def __init__(self) -> None:
        self.tail = np.zeros((2 * TRUE_PEAK_CONTEXT, 2))
        self.peak = 0.0

    def add(self, audio: Audio) -> None:
        buffer = np.concatenate([self.tail, audio])
        self._measure(buffer)
        self.tail = buffer[-2 * TRUE_PEAK_CONTEXT :]

    def finish(self) -> None:
        self._measure(np.concatenate([self.tail, np.zeros((2 * TRUE_PEAK_CONTEXT, 2))]))

    def _measure(self, buffer: Audio) -> None:
        up = signal.resample_poly(buffer, TRUE_PEAK_OVERSAMPLING, 1, axis=0)
        # Only the middle has context on both sides; the edges are covered by the next call.
        start = TRUE_PEAK_CONTEXT * TRUE_PEAK_OVERSAMPLING
        end = (len(buffer) - TRUE_PEAK_CONTEXT) * TRUE_PEAK_OVERSAMPLING
        if end > start:
            self.peak = max(self.peak, float(np.abs(up[start:end]).max()))


class _Clipping:
    def __init__(self, rate: int) -> None:
        self.rate = rate
        self.gap = round(CLIP_MERGE_S * rate)
        self.count = 0
        self.runs: list[list[float]] = []  # start frame, end frame, samples, peak
        self.offset = 0

    def add(self, audio: Audio) -> None:
        level = np.abs(audio)
        clipped = level >= 1.0
        frames = np.flatnonzero(clipped.any(axis=1))
        if len(frames):
            self.count += int(clipped.sum())
            per_frame = clipped.sum(axis=1)[frames]
            peaks = level[frames].max(axis=1)
            rows = zip(
                (frames + self.offset).tolist(), per_frame.tolist(), peaks.tolist(), strict=True
            )
            for frame, samples, peak in rows:
                if self.runs and frame - self.runs[-1][1] <= self.gap:
                    run = self.runs[-1]
                    run[1], run[2], run[3] = frame, run[2] + samples, max(run[3], peak)
                elif len(self.runs) < MAX_CLIP_RUNS:
                    self.runs.append([frame, frame, samples, peak])
        self.offset += len(audio)

    def result(self) -> list[ClipRun]:
        return [
            ClipRun(
                start_s=round(start / self.rate, 3),
                end_s=round((end + 1) / self.rate, 3),
                samples=int(samples),
                peak_dbfs=round(20 * math.log10(peak), 2),
            )
            for start, end, samples, peak in self.runs
        ]


class _Spectrum:
    """Mean power spectrum of the mid signal, 50 % overlapping Hann frames, silence skipped."""

    def __init__(self, rate: int) -> None:
        self.rate = rate
        self.window = signal.windows.hann(FFT_SIZE, sym=False)
        self.carry = np.zeros(0)
        self.power = np.zeros(FFT_SIZE // 2 + 1)
        self.frames = 0
        self.gate = 10 ** (SILENCE_DBFS / 10)

    def add(self, audio: Audio) -> None:
        mid = np.concatenate([self.carry, audio.mean(axis=1)])
        hop = FFT_SIZE // 2
        count = max(0, (len(mid) - FFT_SIZE) // hop + 1)
        if count:
            frames = np.lib.stride_tricks.sliding_window_view(mid, FFT_SIZE)[::hop][:count]
            loud = frames[(frames * frames).mean(axis=1) > self.gate]
            if len(loud):
                self.power += (np.abs(np.fft.rfft(loud * self.window, axis=1)) ** 2).sum(axis=0)
                self.frames += len(loud)
        self.carry = mid[count * hop :]

    def result(self) -> dict[str, float] | None:
        if self.frames == 0:
            return None
        freqs = np.fft.rfftfreq(FFT_SIZE, 1 / self.rate)
        total = float(self.power[(freqs >= 20) & (freqs < 20_000)].sum())
        if total <= 0:
            return None
        bands = {}
        for name, (low, high) in BANDS.items():
            power = float(self.power[(freqs >= low) & (freqs < high)].sum())
            bands[name] = round(_db(power / total), 2) if power > 0 else -120.0
        return bands


class _Stereo:
    """Correlation overall, per window, and below the low-end cutoff."""

    def __init__(self, rate: int) -> None:
        self.window = round(CORRELATION_WINDOW_S * rate)
        self.carry = np.zeros((0, 2))
        self.windows: list[float | None] = []
        self.totals = np.zeros(3)  # sum l*l, r*r, l*r
        self.sos = signal.butter(4, LOW_END_CUTOFF_HZ, "low", fs=rate, output="sos")
        self.state = np.zeros((self.sos.shape[0], 2, 2))
        self.low = np.zeros(4)  # sum l*l, r*r, l*r, frames
        self.gate = 10 ** (CORRELATION_GATE_DBFS / 10)
        self.silence = 10 ** (SILENCE_DBFS / 10)

    def add(self, audio: Audio) -> None:
        low, self.state = signal.sosfilt(self.sos, audio, axis=0, zi=self.state)
        self.low += [*_sums(low), len(low)]
        self.totals += _sums(audio)
        data = np.concatenate([self.carry, audio])
        whole = len(data) // self.window * self.window
        for block in data[:whole].reshape(-1, self.window, 2):
            ll, rr, lr = _sums(block)
            loud = (ll + rr) / (2 * self.window) > self.gate
            self.windows.append(round(_corr(ll, rr, lr), 3) if loud else None)
        self.carry = data[whole:]

    def result(self) -> tuple[float | None, float | None, float | None]:
        ll, rr, lr = self.totals
        overall = round(_corr(ll, rr, lr), 3) if ll > 0 and rr > 0 else None
        l2, r2, lr2, frames = self.low
        if frames == 0 or (l2 + r2) / (2 * frames) <= self.silence:
            return overall, None, None
        mid, side = (l2 + r2 + 2 * lr2) / 4, (l2 + r2 - 2 * lr2) / 4
        ratio = (
            round(_db(side / mid), 2) if side > 0 and mid > 0 else (-120.0 if mid > 0 else 120.0)
        )
        return overall, round(_corr(l2, r2, lr2), 3), ratio


def _sums(audio: Audio) -> npt.NDArray[np.float64]:
    left, right = audio[:, 0], audio[:, 1]
    return np.array([left @ left, right @ right, left @ right])


def _corr(ll: float, rr: float, lr: float) -> float:
    if ll <= 0 or rr <= 0:
        return 0.0
    return float(max(-1.0, min(1.0, lr / math.sqrt(ll * rr))))


def measure_chunks(chunks: Iterator[Audio], rate: int) -> AudioMeasurements:
    """Measure stereo audio delivered in chunks of shape (frames, 2)."""
    loudness, true_peak, clipping = _Loudness(rate), _TruePeak(), _Clipping(rate)
    spectrum, stereo = _Spectrum(rate), _Stereo(rate)
    frames = 0
    sample_peak = 0.0
    for chunk in chunks:
        audio = np.asarray(chunk, dtype=np.float64)
        if not np.isfinite(audio).all():  # a broken take must not poison every number
            audio = np.nan_to_num(audio, nan=0.0, posinf=1.0, neginf=-1.0)
        frames += len(audio)
        if len(audio):
            sample_peak = max(sample_peak, float(np.abs(audio).max()))
        for part in (loudness, true_peak, clipping, spectrum, stereo):
            part.add(audio)
    true_peak.finish()
    integrated, st_max, lra = loudness.result()
    correlation, low_corr, low_ratio = stereo.result()

    def peak_db(value: float) -> float | None:
        return round(20 * math.log10(value), 2) if value > 0 else None

    return AudioMeasurements(
        duration_s=frames / rate,
        sample_rate=rate,
        integrated_lufs=None if integrated is None else round(integrated, 2),
        short_term_max_lufs=None if st_max is None else round(st_max, 2),
        loudness_range_lu=None if lra is None else round(lra, 2),
        sample_peak_dbfs=peak_db(sample_peak),
        true_peak_dbtp=peak_db(max(true_peak.peak, sample_peak)),
        clipped_samples=clipping.count,
        clip_runs=clipping.result(),
        bands_db=spectrum.result(),
        low_end_correlation=low_corr,
        low_end_side_to_mid_db=low_ratio,
        correlation=correlation,
        correlation_window_s=CORRELATION_WINDOW_S,
        correlation_windows=stereo.windows,
    )


def measure_array(audio: Audio, rate: int, chunk_frames: int = CHUNK_FRAMES) -> AudioMeasurements:
    """Measure audio already in memory (tests and synthetic files)."""
    return measure_chunks(
        (audio[i : i + chunk_frames] for i in range(0, len(audio), chunk_frames)), rate
    )


def measure_take(audio_path: Path, chunk_frames: int = CHUNK_FRAMES) -> AudioMeasurements:
    """Measure a checked take (``project_desk.takes.check_take``): stereo 32-bit float WAV."""
    info = read_wav_info(audio_path)
    if info.frames == 0:
        return measure_array(np.zeros((0, 2)), info.sample_rate)
    data = np.memmap(
        audio_path, dtype="<f4", mode="r", offset=info.data_offset, shape=(info.frames, 2)
    )
    return measure_array(data, info.sample_rate, chunk_frames)
