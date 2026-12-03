# 0011. Audio analysis: measurements stored, issues computed on read

- **Status:** accepted
- **Date:** 2026-12-03

## Context

Phase 5 turns takes from audio_monitor (ADR 0010) into issues (PLAN §6.6, §6.7):
- clipping and true peak
- loudness against my target
- low-mid build-up and harshness against my references
- low end stereo
- phase

Constraints:
- The issues must use the same `Issue` model as the project checks (ADR 0009), so phase 6 can suppress both with one set of "artistic choice" rules.
- Thresholds live in a config file and are part of the test set.
- A take can be 30 minutes (about 690 MB of float samples).
- No creative suggestions.

## Decision

**Measure once, judge on read.**
- When a take arrives, one streaming pass measures it and stores `AudioMeasurements` (JSON) on the recording.
- Issues are computed from the stored numbers whenever they are read. The inputs are the thresholds in `analysis/thresholds.toml` and the references for the project's genre tags.
- Changing a threshold or adding a reference therefore needs no re-analysis.
- Settings that change what is measured (band edges, the 150 Hz low-end cutoff, the 0.4 s correlation window, gates) are constants in code with an `ANALYSIS_VERSION`, not thresholds.

**Measurements** (numpy and scipy, no other audio libraries):

| Measurement | How |
|---|---|
| Integrated, short-term max | ITU-R BS.1770-4 K-weighting, 400 ms blocks with 75 % overlap, absolute and relative gates. Checked against the EBU Tech 3341 cases. |
| Loudness range | EBU Tech 3342. Checked against its cases (10 LU, 5 LU). |
| True peak | 4x oversampling (`resample_poly`), with overlap between chunks. Within the BS.1770 tolerance on the intersample case. |
| Clipping | Samples at or above 0 dBFS, merged into time ranges when less than 0.5 s apart |
| Spectral balance | Mean power spectrum of the mid signal (8192-point Hann, 50 % overlap, silent frames skipped). Six bands, each relative to the 20 Hz–20 kHz total. |
| Stereo | Correlation overall and per 0.4 s window; correlation and side-to-mid ratio below 150 Hz |

**Streaming and memory:**
- The WAV is memory-mapped and read in chunks of 2^18 frames.
- Every measurement keeps its own state between chunks.
- A test checks that the chunk size changes nothing.
- 10 minutes of audio takes about 4 s.

**Issues:**
- One rule per issue type, each with a test on a synthetic problem file. The rules are `clipping`, `true_peak`, `loudness` (info only), `low_mid_buildup`, `harshness`, `low_end_stereo` and `phase`.
- Audio issues can carry time ranges, an addition to the shared `Issue` model.
- Band rules need references. Without references for the project's genre, they stay silent rather than guess against a generic curve.

**References:**
- A reference is a take of a reference track, recorded through the same tap. Its measurements are kept as a `ReferenceTrack` for a genre.
- The same signal path means no decoders for MP3 or AAC, and mine and the reference are measured the same way.
- The take leaves its project when it becomes a reference.

**Inbox and matching:**
- An inbox watcher (not recursive) registers each `take-*.json` once its rename lands. It uses `check_take` (ADR 0010), then measures, then matches.
- Matching uses the **version** saved most recently before the take started, within 3 hours (configurable), not the project's last save. A save made after the take must not hide the match.
- With no save in the window, the take is "unassigned" and nothing is guessed.
- I can reassign or unassign a take in the UI.
- A take that fails analysis is stored with its error. A take that breaks the contract is not stored at all.

**Audio stays in the inbox.** Project desk stores numbers, not audio, and never moves or deletes takes. Converting or deleting recordings stays an open decision (PLAN §14).

## Alternatives considered

| Option | Why not |
|---|---|
| Store the issues instead of the measurements | Every threshold change or new reference would need every take re-analysed |
| `pyloudnorm`, `librosa`, `soundfile` | numpy and scipy cover everything here. The format is fixed (float WAV, ADR 0010), so a decoder isn't needed. BS.1770 in about 60 lines is checked against the EBU cases. Fewer dependencies to verify and audit. |
| Load the whole take into memory | Over 2 GB as float64 for a 30-minute take |
| Compare bands to a generic target curve when there are no references | Says nothing about my genre, and would read like a creative judgement |
| Match on the project's last save time | A save after the take would hide the right project |
| Import reference files (MP3, AAC) directly | Needs decoders, and a different signal path than my takes |

## Consequences

- Phase 6 suppression works on fingerprints (`rule:target_id`) of both checks and audio issues.
- Trends are the project's takes over time. The project page lists them with loudness, true peak, clipped samples and issue counts.
- Thresholds are first guesses. They need tuning with real takes and references, like the phase 3 survey. A change to the measurements bumps `ANALYSIS_VERSION`; re-analysing old takes is not built yet.
- The audio stays in the inbox, so the inbox grows by about 23 MB per minute recorded.
