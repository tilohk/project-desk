"""Audio rules: turn stored measurements into issues (ADR 0011).

Each rule is a small function with its own tests on synthetic problem files. Messages describe
measurements and differences from my references, never what would "sound better" (no creative
suggestions, CLAUDE.md).
"""

from collections.abc import Callable
from dataclasses import dataclass, field

from project_desk.analysis.models import BANDS, AudioMeasurements, Thresholds, default_thresholds
from project_desk.checks.issues import SEVERITY_ORDER, Issue, Severity, TimeRange


@dataclass(frozen=True)
class ReferenceProfile:
    """The mean spectral balance of my reference tracks for a project's genres."""

    genres: tuple[str, ...]
    count: int
    bands_db: dict[str, float]


@dataclass(frozen=True)
class AudioContext:
    measurements: AudioMeasurements
    reference: ReferenceProfile | None = None
    thresholds: Thresholds = field(default_factory=default_thresholds)


AudioCheck = Callable[[AudioContext], list[Issue]]


@dataclass(frozen=True)
class AudioRule:
    id: str
    severity: Severity
    title: str
    description: str
    check: AudioCheck


AUDIO_RULES: list[AudioRule] = []


def audio_rule(
    id: str, severity: Severity, title: str, description: str
) -> Callable[[AudioCheck], AudioCheck]:
    def register(check: AudioCheck) -> AudioCheck:
        AUDIO_RULES.append(AudioRule(id, severity, title, description, check))
        return check

    return register


def clock(seconds: float) -> str:
    """``92.4`` → ``1:32``."""
    whole = int(seconds)
    return f"{whole // 60}:{whole % 60:02d}"


def clock_range(start: float, end: float) -> str:
    """``(4.2, 6.1)`` → ``0:04–0:06``; a range within one second is one time: ``0:04``."""
    first, last = clock(start), clock(end)
    return first if first == last else f"{first}–{last}"


def _signed(value: float, unit: str) -> str:
    return f"{value:+.1f} {unit}".replace("-", "−")


def _num(value: float, unit: str) -> str:
    return f"{value:.1f} {unit}".replace("-", "−")


@audio_rule(
    "clipping",
    Severity.WARNING,
    "Clipping",
    "Samples at or above 0 dBFS in the recording, with where they happen.",
)
def clipping(ctx: AudioContext) -> list[Issue]:
    m, limit = ctx.measurements, ctx.thresholds.clipping.max_clipped_samples
    if m.clipped_samples <= limit:
        return []
    runs = m.clip_runs
    peak = max(run.peak_dbfs for run in runs)
    places = f"{len(runs)} place" + ("" if len(runs) == 1 else "s")
    return [
        Issue(
            rule="clipping",
            severity=Severity.WARNING,
            message=(
                f"{m.clipped_samples} clipped samples in {places}, first at "
                f"{clock(runs[0].start_s)}, highest {_signed(peak, 'dBFS')}"
            ),
            target="main output",
            target_id="main",
            value=m.clipped_samples,
            threshold=limit,
            unit="samples",
            time_ranges=tuple(TimeRange(start_s=r.start_s, end_s=r.end_s) for r in runs),
        )
    ]


@audio_rule(
    "true_peak",
    Severity.WARNING,
    "True peak",
    "Peaks between samples (4x oversampled) above the limit, when no samples clip.",
)
def true_peak(ctx: AudioContext) -> list[Issue]:
    m, limits = ctx.measurements, ctx.thresholds.clipping
    if m.true_peak_dbtp is None or m.clipped_samples > limits.max_clipped_samples:
        return []
    if m.true_peak_dbtp <= limits.max_true_peak_dbtp:
        return []
    return [
        Issue(
            rule="true_peak",
            severity=Severity.WARNING,
            message=(
                f"True peak {_num(m.true_peak_dbtp, 'dBTP')}, above "
                f"{_num(limits.max_true_peak_dbtp, 'dBTP')}"
            ),
            target="main output",
            target_id="main",
            value=m.true_peak_dbtp,
            threshold=limits.max_true_peak_dbtp,
            unit="dBTP",
        )
    ]


@audio_rule(
    "loudness",
    Severity.INFO,
    "Loudness target",
    "Integrated loudness compared to my target (information, not a problem to fix).",
)
def loudness(ctx: AudioContext) -> list[Issue]:
    lufs, limits = ctx.measurements.integrated_lufs, ctx.thresholds.loudness
    if lufs is None:
        return []
    diff = lufs - limits.target_lufs
    if abs(diff) <= limits.tolerance_lu:
        return []
    direction = "above" if diff > 0 else "below"
    return [
        Issue(
            rule="loudness",
            severity=Severity.INFO,
            message=(
                f"Integrated loudness {_num(lufs, 'LUFS')}, {abs(diff):.1f} LU {direction} "
                f"the {_num(limits.target_lufs, 'LUFS')} target"
            ),
            target="main output",
            target_id="main",
            value=lufs,
            threshold=limits.target_lufs,
            unit="LUFS",
        )
    ]


def _band_label(band: str) -> str:
    low, high = BANDS[band]

    def hz(value: float) -> str:
        return f"{value / 1000:g} kHz" if value >= 1000 else f"{value:g} Hz"

    return f"{hz(low)}–{hz(high)}"


def _band_excess(ctx: AudioContext, rule_id: str, band: str, excess: float) -> list[Issue]:
    bands, ref = ctx.measurements.bands_db, ctx.reference
    if bands is None or ref is None or band not in ref.bands_db:
        return []
    diff = bands[band] - ref.bands_db[band]
    if diff <= excess:
        return []
    references = f"{ref.count} reference" + ("" if ref.count == 1 else "s")
    return [
        Issue(
            rule=rule_id,
            severity=Severity.WARNING,
            message=(
                f"{_band_label(band)} is {diff:.1f} dB above the mean of {references} "
                f"({', '.join(ref.genres)})"
            ),
            target=_band_label(band),
            target_id=band,
            value=round(diff, 2),
            threshold=excess,
            unit="dB",
        )
    ]


@audio_rule(
    "low_mid_buildup",
    Severity.WARNING,
    "Low-mid build-up",
    "Energy at 200–500 Hz compared to my references for the project's genre.",
)
def low_mid_buildup(ctx: AudioContext) -> list[Issue]:
    return _band_excess(ctx, "low_mid_buildup", "low_mid", ctx.thresholds.bands.low_mid_excess_db)


@audio_rule(
    "harshness",
    Severity.WARNING,
    "Harshness",
    "Energy at 2–5 kHz compared to my references for the project's genre.",
)
def harshness(ctx: AudioContext) -> list[Issue]:
    return _band_excess(ctx, "harshness", "high_mid", ctx.thresholds.bands.high_mid_excess_db)


@audio_rule(
    "low_end_stereo",
    Severity.WARNING,
    "Low end stereo",
    "Stereo width and correlation below 150 Hz.",
)
def low_end_stereo(ctx: AudioContext) -> list[Issue]:
    m, limits = ctx.measurements, ctx.thresholds.low_end
    corr, ratio = m.low_end_correlation, m.low_end_side_to_mid_db
    if corr is None or ratio is None:
        return []
    if corr >= limits.min_correlation and ratio <= limits.max_side_to_mid_db:
        return []
    return [
        Issue(
            rule="low_end_stereo",
            severity=Severity.WARNING,
            message=(
                f"Below 150 Hz: correlation {corr:+.2f} (limit {limits.min_correlation:+.2f}), "
                f"side {_num(ratio, 'dB')} relative to mid "
                f"(limit {_num(limits.max_side_to_mid_db, 'dB')})"
            ).replace("-", "−"),
            target="below 150 Hz",
            target_id="low_end",
            value=corr,
            threshold=limits.min_correlation,
            unit="correlation",
        )
    ]


@audio_rule(
    "phase",
    Severity.WARNING,
    "Phase",
    "Time ranges where the stereo correlation is at or below zero (cancels in mono).",
)
def phase(ctx: AudioContext) -> list[Issue]:
    m, limits = ctx.measurements, ctx.thresholds.phase
    width = m.correlation_window_s
    ranges: list[TimeRange] = []
    lowest = 1.0
    start: int | None = None
    run_low = 1.0
    for index, value in enumerate([*m.correlation_windows, None]):
        if value is not None and value <= limits.max_correlation:
            if start is None:
                start, run_low = index, value
            run_low = min(run_low, value)
            continue
        if start is not None and (index - start) * width >= limits.min_duration_s:
            ranges.append(TimeRange(start_s=round(start * width, 3), end_s=round(index * width, 3)))
            lowest = min(lowest, run_low)
        start = None
    if not ranges:
        return []
    total = sum(r.end_s - r.start_s for r in ranges)
    first = ranges[0]
    return [
        Issue(
            rule="phase",
            severity=Severity.WARNING,
            message=(
                f"Correlation at or below {limits.max_correlation:g} for {total:.1f} s in "
                f"{len(ranges)} range{'' if len(ranges) == 1 else 's'}, first "
                f"{clock_range(first.start_s, first.end_s)}, lowest {lowest:+.2f}"
            ).replace("-", "−"),
            target="main output",
            target_id="main",
            value=lowest,
            threshold=limits.max_correlation,
            unit="correlation",
            time_ranges=tuple(ranges),
        )
    ]


def run_audio_rules(ctx: AudioContext) -> list[Issue]:
    """Every audio rule's issues, most severe first, in rule order within a severity."""
    order = {r.id: index for index, r in enumerate(AUDIO_RULES)}
    issues = [issue for r in AUDIO_RULES for issue in r.check(ctx)]
    return sorted(issues, key=lambda i: (SEVERITY_ORDER[i.severity], order[i.rule]))
