# 0009. Project checks: rules in code, issues computed on demand

- **Status:** accepted
- **Date:** 2026-12-02

## Context

Phase 3 adds technical checks on the `.als` file (PLAN §6.4). They must produce the same **Issue** objects that audio analysis will produce in phase 5, so both share the "artistic choice" suppression rules and the report in phase 6. The checks should flag real problems in my library, not my normal way of working.

A survey of the latest version of my 77 sets decided which planned rules are possible and where the thresholds go:

| Planned rule | Found in my library | Decision |
|---|---|---|
| Missing samples | 23 of 1,764 files missing in 7 sets; 152 more found only through the path relative to the project | Rule, **error** |
| Sample rate mismatch | Not stored in the `.als` (an audio device setting) | Not possible from the file; belongs to audio analysis (phase 5) |
| Main fader above 0 dB | All 77 at 0 dB | Rule, warning (cheap guard) |
| No limiter on main | 34 have nothing on main, 34 a native Limiter | Rule, warning, **only for projects in mixing or done**, so sketches are not flagged |
| Extreme track gain | 2 tracks at +0.02 dB, 18 below −40 dB | Warning above +1 dB (not rounding); info below −40 dB when the track has clips |
| Muted / unused tracks | 288 switched off, 98 without clips, out of 1,026 | Info only: keeping alternatives switched off is how I work |
| Heavy plugins not frozen | No frozen tracks; CPU load is not in the file | Not readable reliably; skipped |

## Decision

- `project_desk.checks`: each rule is a small function `CheckContext -> list[Issue]` with an id, a severity (error, warning, info), a title and a description, registered in `RULES` and tested on its own. Messages are written in code from parsed values. No LLM.
- `Issue` is a Pydantic model with the rule, severity, message, target, measured value, threshold and unit, plus a **fingerprint** (`rule:target_id`). Target ids are Ableton track ids, sample paths or `main`, which stay the same across saves and renames, so phase 6 can match "the same issue" in later versions.
- Checks run **on demand on the latest version** (`GET /api/projects/{id}/issues`), not stored. They take milliseconds (3 ms for the slowest set), and "missing sample" depends on the disk right now, so a stored result would go stale. A table for issues comes with audio analysis, whose results are expensive to compute.
- Sample files are only checked for existence, never opened. Paths in the set are untrusted; a broken path counts as missing.

## Alternatives considered

| Option | Why not |
|---|---|
| Store issues per version at import | Stale for missing samples; storage and a migration for something that is cheap to compute |
| Rules as configuration (YAML) | Each rule needs code anyway (rack recursion, relative paths); a function plus a test is clearer |
| One issue per rule per project ("12 tracks switched off") | Loses the per-track fingerprint that suppression rules need; the UI groups by rule instead |

## Consequences

- On my library: missing samples in 7 sets (recordings in deleted "Temp Project" folders, deleted takes, a moved MP3 collection), switched-off and empty tracks as notes. The UI shows errors and warnings open and notes collapsed.
- Setting a project to "mixing" or "done" adds the limiter check immediately.
- Audio analysis (phase 5) adds rules of its own that return the same `Issue`, with an optional recording instead of a version.
