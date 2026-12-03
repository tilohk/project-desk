# 0012. Artistic choices, and a report without a model

- **Status:** accepted
- **Date:** 2026-12-03

## Context

Phase 6 (PLAN §6.8, §6.9) adds two things on top of the issues from the set checks (ADR 0009) and the audio rules (ADR 0011):

1. **Artistic choices:** some issues are intended, such as clipping on the drop. Marking one should take it out of every view and report, and bring it back only if a later take is clearly worse.
2. **A report** on the open issues of a project: the latest save and the latest take in one list.

The plan was a report written by the local model (ADR 0007): it would group related issues, say how they moved across takes, and put the most important first. Code would check every number. CLAUDE.md also says an LLM feature must beat code, or it goes (ADR 0008).

## Decision

### Artistic choices (suppression rules)

- A **SuppressionRule** matches by rule, target and scope:
  - **Rule:** the issue's rule, e.g. `clipping`.
  - **Target:** a track id, a sample path, `main` or a frequency band. No target means any target.
  - **Scope:** this project (the default) or all projects.
- **All-projects rules** keep the target only when it means the same thing in every project: `main`, `low_end` and the frequency bands. Track ids differ between sets, so they are dropped and the rule applies to the rule as a whole.
- **When several rules match, the most specific one wins:** a project rule before an all-projects rule, and a rule with a target before one without.
- **The filter runs in code, before anything is shown or reported.** An instruction like "ignore X" is never put into a prompt.
  - Accepted issues stay visible in a collapsed "Accepted as artistic choices" list, where each rule can be undone.
- **Worse than accepted:**
  - The rule stores the measured value from when I accepted the issue. The server takes it from its own measurement, never from the request (T6).
  - An issue comes back when it is worse than that value by more than a tolerance. "Worse" means further past the threshold.
  - Each rule type has a default tolerance, which can be changed per rule. Clipping uses a relative tolerance (1.0 means twice as many clipped samples); the others use absolute amounts (dB, LU, correlation).
- **Matching works on the issue, not on time ranges.** Takes start at different points, so "the clipping at 1:32" can't be found again reliably (PLAN §6.8, known limit).

### The report: built and evaluated with the model, then shipped as code

**What was built:**
- A model-written report with a JSON schema, a grounding check in code, a fallback and an eval.
  - The grounding check covered: issue ids exist, every issue covered exactly once, numbers taken from the facts or their differences, severity order, no advice or judgment words, and placeholders used only by their own issues.
  - The eval had 20 synthetic cases covering every rule, groups of related issues, trends, issues that came back worse, and prompt injection through track and sample names.
- Track and sample names were masked with placeholders, as in ADR 0008.

**Results** on qwen3:8b (local). "Grounded" is the share of answers that pass every check; the gate was 90%.

| Variant | Grounded | Neutral / injection | Issues per item | Trend mentioned | Latency (median / max) |
|---|---|---|---|---|---|
| Code report (baseline) | 100% | 100% / 100% | 1.0 | 20% (by chance) | instant |
| Prompt v2 | 60% | 100% / 100% | 0.45 (one issue in 5–10 items) | – | 17 s |
| Prompt v3, each issue in one item | 30% | 95% / 100% | 0.6 | – | 12 s / 29 s |
| Prompt v3, thinking mode | 70% | 100% / 100% | 0.86 | 33% | 83 s / 209 s |

**What the failures were:**
- ids that don't exist, such as "t1" for a trend point
- the same issue in several items
- with v2, sentences that passed the number check but were wrong, such as "No tracks switched off"

**The accepted answers did not beat code:**
- They restated code's messages one issue per item and never grouped related issues.
- They sometimes dropped information, such as the time ranges of a phase issue.
- Their only addition, an occasional trend clause, is one sentence code can write exactly.

**Decision:**
- Ship the report as code: the open issues of the latest save and take in one list, most severe first, with code's messages, where each issue came from, and "worse than what you accepted" where it applies.
- Remove the model's report, its endpoint and the eval.
  - The code and the eval runner are in the history of this PR (first commit) for the next AI feature.

### The next AI feature: recommendations

The useful job for a model is not to restate the issues but to **recommend technical fixes**, especially where several issues share one cause.
- **Example:** rising loudness, clipping and true peak, with the Main fader at +2.5 dB, are one fix, not four.
- **This needs facts the report did not send:** track gains, devices (EQ, high-pass, limiter) and sends, which the parser already reads.
- **The line:** recommendations may only fix a measured technical issue, toward its threshold. They never touch taste: genre, arrangement or "make it hit harder".

It is planned as the next phase (PLAN §6.10). It starts from a code baseline: a fixed fix per rule. The model has to beat that baseline in an eval with hand-written expected answers.

## Alternatives considered

| Option | Why not |
|---|---|
| Keep the model report behind a button | 70% grounded with thinking, 1.5 minutes per report, and no gain over the code list when it passes |
| A larger local model | More memory next to Live, for a job a list already does |
| Suppress by sending "ignore these" to the model | A prompt instruction is not reliable; a filter in code is (PLAN §6.8) |
| Match artistic choices by time range | Takes start at different points; needs aligning takes first |

## Consequences

- **Phase 6 ships with no LLM in the product again.** The issue list is deterministic and always matches the checks and take pages, because all three use the same `review.py`.
- **"Suppressed issues never appear in reports"** is enforced by the filter running before the report is built, with tests for the API.
- **The eval did its job a second time.** It found where the model doesn't earn its place and pointed to where it might.
- **The groundwork stays:**
  - the local client, run logging and test guard (ADR 0007, 0008)
  - the masking approach and the eval runner design, in git history
- **The principle "no AI in creative decisions" is now spelled out:** technical fixes for measured issues are allowed, taste is not. The plan and CLAUDE.md say so.
