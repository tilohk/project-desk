# 0010. Recorded takes: a file contract between audio_monitor and project desk

- **Status:** accepted
- **Date:** 2026-12-02

## Context

Phase 4 adds recording to audio_monitor, the Swift meter app that already taps Ableton's audio with a Core Audio process tap (PLAN §6.5). Project desk analyses those recordings in phase 5. The two programs are separate repositories in different languages, and the inbox folder between them is untrusted: any local process can write there (threat model T7).

Constraints:
- The IO thread must not do file access, allocation or locks, or the meter (and the take) drops audio.
- Project desk must never read a half-written file.
- Lost audio must be visible, not silent.
- The contract must be checkable on both sides and change only on purpose.

## Decision

**Files.** Each take is `take-<UTC time>.wav` (32-bit float, stereo, the tap's sample rate, with a `fact` chunk) plus `take-<UTC time>.json`, the sidecar. Both are written as `*.partial` and renamed when complete: first the WAV, then the JSON. **A JSON file means the take is finished**; the inbox watcher (phase 5) only looks at `take-*.json`.

**Sidecar contract v1.** The Pydantic model `project_desk.takes.sidecar.TakeSidecar` is the source of truth; `schemas/take-sidecar.v1.json` (JSON Schema 2020-12) is generated from it and a test fails if they differ. Compared with the draft in PLAN §6.5 it adds `frames` (the WAV's frame count), so the WAV can be checked without reading audio. The model:
- rejects unknown fields and any `schema_version` other than 1 (no minor versions: any change bumps the version);
- allows only a bare file name matching `take-…Z(-n).wav`, so no path can point outside the inbox, and it must have the sidecar's own name;
- rejects NaN and infinity, requires a timezone, and checks that `duration_s = frames / sample_rate` and that clip events fall inside the take;
- has size limits: 64 KB per sidecar, at most 256 clip events, at most 30 minutes.

`project-desk-check-take take-….json` checks a take from the command line: the sidecar, and a WAV header that matches it (format, channels, rate, frame count). It reads only the header, with bounded reads; symlinks are rejected.

**Recording in audio_monitor.**
- The IO proc copies frames into a second lock-free FIFO (8 MB, about 21 s at 48 kHz). Unlike the meter's ring buffer it never overwrites: when it is full, the frames are counted in `dropped_frames`.
- A writer queue drains it every 50 ms, writes the WAV and measures the live metrics (integrated loudness, sample peak, clip events) from exactly the samples it writes. The live metrics are for display; project desk's analysis produces the official numbers.
- A take stops on the user's command, at 30 minutes, or when the capture restarts (a gap the file would not show). Empty or failed takes leave no files behind.
- Start and stop from the menu (also the right-click menu of the bar) or the global hotkey ⌃⌥⌘R (Carbon hotkey, no Accessibility permission). The bar shows a red timer and the menu bar icon turns red while recording.
- `--selftest` records synthetic signals and checks the WAV bit for bit, the sidecar, overflow counting and the clean-up of empty takes.

## Alternatives considered

| Option | Why not |
|---|---|
| Reuse the meter's ring buffer for recording | It overwrites old audio by design; a slow disk would lose audio without anyone noticing |
| Write the file on the IO thread | File access can block; that would cause dropouts in the meter and the take |
| One combined file (e.g. a WAV with a JSON chunk) | Harder to validate without reading the audio, and a custom chunk is not what other tools expect |
| JSON Schema as the source, Pydantic generated from it | Pydantic gives the extra cross-field checks (duration, clip times) and is what the platform uses everywhere; the generated schema still documents the contract for the Swift side |
| Allow unknown fields for forward compatibility | The inbox is untrusted; strict parsing is simpler to reason about. Changes bump `schema_version` |
| Inbox inside project desk's data folder | audio_monitor should not know project desk's internals; the inbox is a setting on both sides (default `~/Music/audio_monitor/Inbox`) |

## Consequences

- Phase 5 builds the inbox watcher on `check_take` and only has to add matching to projects and the analysis.
- The Swift side has no automated check against the JSON Schema; the end-to-end check is recording a take and running `project-desk-check-take` on it. If audio_monitor ever gets CI, it can run that.
- 30 minutes at 48 kHz is about 690 MB of float WAV. Converting or deleting recordings after analysis is still an open decision (PLAN §14).
- "No dropouts at normal load" is measured per take (`dropped_frames`), so it is checked on every real recording, not once.
