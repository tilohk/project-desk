"""Audio analysis on synthetic problem files (PLAN §8): did it find the problem, with the right
value and time range? Loudness cases follow EBU Tech 3341 and 3342."""

import math
from pathlib import Path

import numpy as np
import pytest

from project_desk.analysis.measure import measure_array, measure_take
from project_desk.analysis.models import (
    AudioMeasurements,
    Thresholds,
    default_thresholds,
    load_thresholds,
)
from project_desk.analysis.rules import (
    AUDIO_RULES,
    AudioContext,
    ReferenceProfile,
    clock,
    clock_range,
    run_audio_rules,
)
from project_desk.checks import Issue
from project_desk.takes.wav import read_wav_info
from tests.synthetic_audio import (
    RATE,
    Audio,
    band_boost,
    noise,
    seconds,
    silence,
    sine,
    write_take,
)


def issues_for(
    audio: Audio, *, reference: ReferenceProfile | None = None, rate: int = RATE
) -> list[Issue]:
    return run_audio_rules(
        AudioContext(measurements=measure_array(audio, rate), reference=reference)
    )


def by_rule(issues: list[Issue], rule: str) -> Issue | None:
    return next((issue for issue in issues if issue.rule == rule), None)


# --- Loudness (EBU Tech 3341 / 3342) -------------------------------------------------------


@pytest.mark.parametrize("rate", [44_100, 48_000, 96_000])
@pytest.mark.parametrize("level", [-23.0, -33.0])
def test_stereo_sine_reads_its_level(rate: int, level: float) -> None:
    m = measure_array(sine(level, 20, rate=rate), rate)
    assert m.integrated_lufs == pytest.approx(level, abs=0.1)
    assert m.short_term_max_lufs == pytest.approx(level, abs=0.1)


def test_relative_gate() -> None:
    audio = np.concatenate([sine(-36, 10), sine(-23, 60), sine(-36, 10)])
    assert measure_array(audio, RATE).integrated_lufs == pytest.approx(-23, abs=0.1)


def test_absolute_gate() -> None:
    audio = np.concatenate([sine(-72, 10), sine(-36, 20), sine(-72, 10)])
    assert measure_array(audio, RATE).integrated_lufs == pytest.approx(-36, abs=0.1)


@pytest.mark.parametrize(("second", "expected"), [(-30.0, 10.0), (-15.0, 5.0)])
def test_loudness_range(second: float, expected: float) -> None:
    audio = np.concatenate([sine(-20, 20), sine(second, 20)])
    assert measure_array(audio, RATE).loudness_range_lu == pytest.approx(expected, abs=0.2)


def test_true_peak_between_samples() -> None:
    # A quarter of the sample rate at 45°: every sample sits 3 dB below the real peak.
    m = measure_array(sine(-6, 5, freq=RATE / 4, phase=math.pi / 4), RATE)
    assert m.sample_peak_dbfs == pytest.approx(-9.03, abs=0.05)
    # BS.1770-4 allows +0.2 / -0.4 dB for 4x oversampling.
    assert m.true_peak_dbtp is not None
    assert -6.4 <= m.true_peak_dbtp <= -5.8


def test_silence_measures_nothing_and_has_no_issues() -> None:
    m = measure_array(silence(3), RATE)
    assert m.integrated_lufs is None
    assert m.true_peak_dbtp is None
    assert m.bands_db is None
    assert m.correlation is None
    assert m.low_end_correlation is None
    assert set(m.correlation_windows) == {None}
    assert run_audio_rules(AudioContext(measurements=m)) == []


def test_empty_audio() -> None:
    m = measure_array(np.zeros((0, 2)), RATE)
    assert m.duration_s == 0
    assert m.integrated_lufs is None


def test_non_finite_samples_do_not_poison_the_results() -> None:
    audio = sine(-20, 5)
    audio[100] = [np.nan, np.inf]
    m = measure_array(audio, RATE)
    assert m.integrated_lufs is not None
    assert math.isfinite(m.integrated_lufs)


# --- Rules -----------------------------------------------------------------------------


def test_every_rule_has_metadata() -> None:
    ids = [r.id for r in AUDIO_RULES]
    assert ids == [
        "clipping",
        "true_peak",
        "loudness",
        "low_mid_buildup",
        "harshness",
        "low_end_stereo",
        "phase",
    ]
    assert all(r.title and r.description for r in AUDIO_RULES)


def test_clipping_with_time_ranges() -> None:
    quiet = noise(10, -30)
    loud = np.clip(sine(3.5, 0.5, freq=100), -1, 1)  # 1.5 x full scale, hard-clipped
    audio = quiet.copy()
    audio[seconds(4) : seconds(4.5)] = loud
    audio[seconds(8) : seconds(8.5)] = loud
    expected = int((np.abs(audio) >= 1).sum())

    m = measure_array(audio, RATE)
    assert m.clipped_samples == expected
    assert [(r.start_s, r.end_s) for r in m.clip_runs] == [
        pytest.approx((4.0, 4.5), abs=0.01),
        pytest.approx((8.0, 8.5), abs=0.01),
    ]
    issue = by_rule(run_audio_rules(AudioContext(measurements=m)), "clipping")
    assert issue is not None
    assert issue.value == expected
    assert issue.message.startswith(f"{expected} clipped samples in 2 places, first at 0:04")
    assert [(r.start_s, r.end_s) for r in issue.time_ranges] == [
        (r.start_s, r.end_s) for r in m.clip_runs
    ]
    # With clipped samples, the true peak is not reported a second time.
    assert by_rule(run_audio_rules(AudioContext(measurements=m)), "true_peak") is None


def test_clips_close_together_are_one_range() -> None:
    audio = noise(3, -30)
    for start in (1.0, 1.2, 1.4):
        audio[seconds(start)] = [1.0, 1.0]
    m = measure_array(audio, RATE)
    assert m.clipped_samples == 6
    assert len(m.clip_runs) == 1
    assert m.clip_runs[0].start_s == pytest.approx(1.0, abs=0.001)
    assert m.clip_runs[0].end_s == pytest.approx(1.4, abs=0.001)


def test_true_peak_issue_without_clipped_samples() -> None:
    issues = issues_for(sine(-0.5, 3, freq=RATE / 4, phase=math.pi / 4))
    issue = by_rule(issues, "true_peak")
    assert issue is not None
    assert by_rule(issues, "clipping") is None
    assert issue.value == pytest.approx(-0.5, abs=0.3)
    assert issue.threshold == -1.0


def test_true_peak_below_the_limit_is_fine() -> None:
    assert by_rule(issues_for(sine(-3, 3)), "true_peak") is None


@pytest.mark.parametrize(("level", "flagged"), [(-9.0, True), (-14.0, False), (-17.0, True)])
def test_loudness_target(level: float, flagged: bool) -> None:
    issue = by_rule(issues_for(sine(level, 10)), "loudness")
    assert (issue is not None) == flagged
    if issue is not None:
        assert issue.value == pytest.approx(level, abs=0.1)
        assert issue.threshold == -14.0
        assert ("above" in issue.message) == (level > -14)


def _reference(audio: Audio) -> ReferenceProfile:
    bands = measure_array(audio, RATE).bands_db
    assert bands is not None
    return ReferenceProfile(genres=("techno",), count=1, bands_db=bands)


def _expected_band_excess(low: float, high: float, gain_db: float) -> float:
    """White noise: the band's share of the 20 Hz to 20 kHz power, after the boost."""
    share = (high - low) / (20_000 - 20)
    return gain_db - 10 * math.log10(1 + (10 ** (gain_db / 10) - 1) * share)


def test_low_mid_boost_against_a_reference() -> None:
    base = noise(20, -20)
    boosted = band_boost(base, 200, 500, 6.0)
    issue = by_rule(issues_for(boosted, reference=_reference(base)), "low_mid_buildup")
    assert issue is not None
    assert issue.value == pytest.approx(_expected_band_excess(200, 500, 6.0), abs=0.15)
    assert issue.target_id == "low_mid"
    assert "200 Hz–500 Hz" in issue.message
    assert "1 reference (techno)" in issue.message


def test_harshness_boost_against_a_reference() -> None:
    base = noise(20, -20)
    boosted = band_boost(base, 2_000, 5_000, 6.0)
    issues = issues_for(boosted, reference=_reference(base))
    issue = by_rule(issues, "harshness")
    assert issue is not None
    assert issue.value == pytest.approx(_expected_band_excess(2_000, 5_000, 6.0), abs=0.15)
    assert by_rule(issues, "low_mid_buildup") is None


def test_small_boost_and_same_balance_are_fine() -> None:
    base = noise(20, -20)
    reference = _reference(base)
    assert by_rule(issues_for(base, reference=reference), "low_mid_buildup") is None
    small = band_boost(base, 200, 500, 2.0)
    assert by_rule(issues_for(small, reference=reference), "low_mid_buildup") is None


def test_no_band_issues_without_references() -> None:
    boosted = band_boost(noise(10, -20), 200, 500, 12.0)
    issues = issues_for(boosted)
    assert by_rule(issues, "low_mid_buildup") is None
    assert by_rule(issues, "harshness") is None


def test_out_of_phase_bass() -> None:
    bass = sine(-12, 5, freq=60)
    bass[:, 1] *= -1
    m = measure_array(bass, RATE)
    assert m.low_end_correlation == pytest.approx(-1, abs=0.01)
    issue = by_rule(run_audio_rules(AudioContext(measurements=m)), "low_end_stereo")
    assert issue is not None
    assert issue.value == pytest.approx(-1, abs=0.01)


def test_wide_bass() -> None:
    left = sine(-12, 5, freq=60)
    right = sine(-12, 5, freq=60, phase=math.pi / 2)
    bass = np.stack([left[:, 0], right[:, 0]], axis=1)
    m = measure_array(bass, RATE)
    assert m.low_end_correlation == pytest.approx(0, abs=0.05)
    assert by_rule(run_audio_rules(AudioContext(measurements=m)), "low_end_stereo") is not None


def test_mono_bass_is_fine() -> None:
    m = measure_array(sine(-12, 5, freq=60), RATE)
    assert m.low_end_correlation == pytest.approx(1, abs=0.01)
    assert m.low_end_side_to_mid_db == -120.0
    assert by_rule(run_audio_rules(AudioContext(measurements=m)), "low_end_stereo") is None


def test_phase_inversion_time_range() -> None:
    audio = noise(10, -20)
    audio[seconds(4) : seconds(6), 1] *= -1
    # 0.1 s glitch: no 0.4 s window reaches zero correlation, so it is not reported.
    audio[seconds(8.0) : seconds(8.1), 1] *= -1
    issue = by_rule(issues_for(audio), "phase")
    assert issue is not None
    assert [(r.start_s, r.end_s) for r in issue.time_ranges] == [(4.0, 6.0)]
    assert issue.value == pytest.approx(-1, abs=0.01)
    assert "for 2.0 s in 1 range, first 0:04–0:06" in issue.message


def test_silent_windows_are_not_judged_for_phase() -> None:
    audio = np.concatenate([noise(2, -20), silence(2), noise(2, -20)])
    m = measure_array(audio, RATE)
    assert m.correlation_windows[5:10] == [None] * 5
    assert by_rule(run_audio_rules(AudioContext(measurements=m)), "phase") is None


def test_issues_are_sorted_by_severity() -> None:
    audio = noise(10, -6)
    audio[seconds(1) : seconds(2), 1] *= -1
    audio[seconds(5)] = [1.0, 1.0]
    issues = issues_for(audio)
    # The inverted second also makes the bass wide (side at -9.5 dB against mid).
    assert [i.rule for i in issues] == ["clipping", "low_end_stereo", "phase", "loudness"]


# --- Streaming, files and thresholds ---------------------------------------------------------


def test_chunk_size_does_not_change_any_result() -> None:
    audio = band_boost(noise(12, -18, mono=False), 200, 500, 4.0)
    audio[seconds(3) : seconds(5), 1] = -audio[seconds(3) : seconds(5), 0]
    audio[seconds(7) : seconds(7) + 50] = 1.2
    results = [measure_array(audio, RATE, size).model_dump() for size in (999, 4096, 1 << 18)]
    assert results[0] == results[1] == results[2]


def test_measuring_a_take_file(tmp_path: Path) -> None:
    audio = band_boost(noise(6, -18), 200, 500, 3.0)
    sidecar = write_take(tmp_path, audio)
    wav = sidecar.with_suffix(".wav")
    assert read_wav_info(wav).frames == len(audio)
    from_file = measure_take(wav, chunk_frames=10_000)
    in_memory = measure_array(audio.astype(np.float32).astype(np.float64), RATE)
    assert from_file == in_memory


def test_measuring_an_empty_take_file(tmp_path: Path) -> None:
    sidecar = write_take(tmp_path, np.zeros((0, 2)))
    assert measure_take(sidecar.with_suffix(".wav")).duration_s == 0


def test_thresholds_file_is_valid() -> None:
    thresholds = default_thresholds()
    assert thresholds.clipping.max_clipped_samples == 0
    assert thresholds.loudness.target_lufs == -14.0


def test_custom_thresholds_change_issues_not_measurements(tmp_path: Path) -> None:
    text = Path("src/project_desk/analysis/thresholds.toml").read_text()
    custom = tmp_path / "thresholds.toml"
    custom.write_text(text.replace("target_lufs = -14.0", "target_lufs = -9.0"))
    thresholds = load_thresholds(custom)
    m = measure_array(sine(-9, 10), RATE)
    assert by_rule(run_audio_rules(AudioContext(measurements=m)), "loudness") is not None
    ctx = AudioContext(measurements=m, thresholds=thresholds)
    assert by_rule(run_audio_rules(ctx), "loudness") is None


def test_invalid_thresholds_are_rejected(tmp_path: Path) -> None:
    custom = tmp_path / "thresholds.toml"
    custom.write_text("[clipping]\nmax_clipped_samples = -1\n")
    with pytest.raises(ValueError, match="clipping"):
        load_thresholds(custom)


def test_measurements_round_trip_through_json() -> None:
    m = measure_array(noise(3, -20), RATE)
    assert AudioMeasurements.model_validate_json(m.model_dump_json()) == m
    assert isinstance(Thresholds.model_json_schema(), dict)


@pytest.mark.parametrize(("value", "text"), [(0, "0:00"), (92.4, "1:32"), (3600, "60:00")])
def test_clock(value: float, text: str) -> None:
    assert clock(value) == text


@pytest.mark.parametrize(
    ("start", "end", "text"),
    [(4.2, 6.1, "0:04–0:06"), (0.2, 0.7, "0:00"), (59.5, 60.2, "0:59–1:00"), (12.0, 12.9, "0:12")],
)
def test_clock_range(start: float, end: float, text: str) -> None:
    assert clock_range(start, end) == text
