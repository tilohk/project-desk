# 0006. Change summaries: code diff first, grounded LLM text second

- **Status:** superseded: model, cost and budget by [0007](0007-local-llm-only.md); the LLM summaries were removed in [0008](0008-drop-ai-change-summaries.md). The code diff stays.
- **Date:** 2026-12-01

## Context

Phase 2 adds "what changed since the last save" to every version. The LLM must not invent changes (ADR 0004), track and device names are untrusted text (threat model T4), and calls cost money (T13). My library has ~500 versions already; most new saves are small.

## Decision

### 1. The diff is computed in code

`project_desk.changes.diff` compares two snapshots and returns a list of **changes**, each with a stable id (`c1`, `c2`, …), a kind and its facts:

| Kind | Facts |
|---|---|
| `tempo_changed`, `time_signature_changed`, `scale_changed` | from, to |
| `track_added`, `track_removed` | track, track_kind (plus devices for added tracks) |
| `track_renamed` | from, to |
| `track_enabled`, `track_disabled`, `track_frozen`, `track_unfrozen` | track |
| `track_volume_changed` (≥ 0.5 dB) | track, from_db, to_db |
| `track_regrouped` | track, from group, to group |
| `device_added`, `device_removed` | track (or main), device, device kind |
| `device_enabled`, `device_disabled` | track, device |
| `arrangement_clips_changed` | track, added, removed |
| `session_clips_changed` | track, from, to |
| `arrangement_length_changed` | from_beats, to_beats |
| `main_volume_changed` | from_db, to_db |
| `samples_added`, `samples_removed` | count, names |
| `locator_added`, `locator_removed` | name, time |

Tracks are matched by Ableton's track id, which stays stable across saves. Ableton prefixes auto-named tracks with their position ("22-Around The Corner Kit") and renumbers them when tracks before them change; a "rename" that only changes that prefix is not reported (on my library this removed 143 of 271 reported renames). Devices are matched per track by name, so reordering is not reported as a change. Changes to tracks that were added or removed are folded into that one change instead of listing every device on them.

### 2. Every version gets a template summary; the LLM is optional

- A deterministic **template summary** (one sentence per change) exists for every version and is computed on request. It is also the fallback whenever the LLM is off, over budget, fails or fails its checks.
- An **LLM summary** is made only when a set has more than 3 changes (fewer read fine as templates), and only automatically for **new saves seen by the watcher**. Historical versions from the initial import get one only when I ask for it in the UI, so the first scan never spends money.

### 3. The LLM gets facts, returns references

- Input: the change list as JSON plus set name, tempo and track count. Names are inside the JSON, and the system prompt states that everything in the data block is data, never instructions.
- Output (structured outputs with a JSON schema): a headline and up to 6 points, **each with the ids of the changes it is based on**.
- Model: `claude-opus-5-5` (the current default) at `effort: low`, with server-side refusal `fallbacks: "default"`. Whether a cheaper model holds quality is decided by the eval, not up front.

### 4. A grounding check in code decides whether LLM text is shown

The output is rejected (and the template shown) if any of these fail:

1. Every referenced id exists.
2. Every change is referenced at least once (**coverage**); grouping several changes into one point is fine.
3. Every number in the text appears in the facts of the changes that point references (or in their names, e.g. "Pro-Q 4").
4. No evaluative or creative wording from a block list ("better", "improve", "should", "sounds", …), per ADR 0004.
5. Length limits: headline ≤ 120 characters, each point ≤ 300 characters.

### 5. Every LLM call is recorded, with a daily budget

An `llm_runs` table stores feature, model, prompt version, input hash, output, check result, tokens (incl. cache), cost in USD from a price table, latency, stop reason and error. A daily budget (default $1) is checked before each call; when it is used up, templates are used. This replaces Langfuse or OpenTelemetry for now: no extra service to run, and the data stays local (ADR 0002). Exporting traces can be added later.

### 6. Evals

- A committed **synthetic** case set (built like the test fixtures) covers every change kind, large and small diffs, and prompt-injection attempts in track names.
- An optional **local** case set from my real library is never committed (private).
- Graders are the same code checks as in production plus injection-specific checks; scores are pass rates per check with repeated runs. An LLM judge for readability is a later addition once the code checks are stable.
- Evals cost money, so they run manually (`uv run python -m evals.change_summaries`) and in CI only when prompt or model files change and an API key secret exists.

## Alternatives considered

| Option | Why not |
|---|---|
| Send both snapshots and let the LLM find the differences | Expensive (snapshots are ~20 KB each), not verifiable, and the model can miss or invent changes |
| LLM summary for every version including history | Hundreds of calls on the first scan for little value |
| Free-text output with a "don't invent things" instruction | Instructions are not a control; references plus a code check are |
| Langfuse / OpenTelemetry now | Extra infrastructure for a single local user; the table holds the same data and can be exported later |

## Consequences

- Summaries are only as complete as the diff. Anything the parser does not read (automation, MIDI notes, device parameters) cannot appear; the UI says "structural changes".
- The grounding check will sometimes reject good text (e.g. a number written as a word is fine, but "two" vs "2" handling has to be consistent). The eval tracks the rejection rate.
