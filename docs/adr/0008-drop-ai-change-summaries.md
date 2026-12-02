# 0008. Drop AI change summaries

- **Status:** accepted; supersedes the LLM parts of [0006](0006-change-summaries.md). The local-model decision in [0007](0007-local-llm-only.md) stays for later AI features.
- **Date:** 2026-12-02

## Context

Phase 2 shipped AI summaries of the changes between two saves, with everything ADR 0004 asks for: a JSON schema, a grounding check in code, a template fallback and an eval. Six prompt versions were measured on a local `qwen3:8b` (details in ADR 0007):

| | Result |
|---|---|
| Diffs over 10 changes | Unreliable whatever the prompt: the model groups by counting and counts wrong. At most 33% accepted, down to 0% once the check was strict. |
| Diffs of 4–10 changes | 84% accepted, 15 s per summary. The rest were miscounted numbers the check rejected. |
| Prompt injection | Prompt-only separation failed once (a track name steered the headline). Masking names in code fixed it by design. |

Along the way the fallback got better than the feature. The grouped sentences written in code (one sentence per kind of change, totals computed in code) turned out to be exact, complete and short: 6 sentences on median for diffs over 10 changes, checked on all 428 real save pairs.

Using it on my own projects, the AI summary added nothing: the diff is already summarized, the numbers have to be checked anyway, and a second, less reliable version of the same facts is noise.

## Decision

- Remove AI change summaries: the summary module, background worker, summary and usage endpoints, the AI parts of the UI, the `change_summaries` table (migration `0b8e2d7c4f19`) and the change-summary eval.
- Keep the grouped sentences as the change view for every version.
- Keep the reusable parts for the next AI feature: the local Ollama client with its loopback check, `llm_runs` logging, the scripted fake for tests, and the guard that stops tests from calling a real model.
- The next AI feature is the report on measured mix issues in phase 6, where turning numbers into readable, specific advice is something code can't easily do.

## Alternatives considered

| Option | Why not |
|---|---|
| Keep it for 4–10 changes | Works 84% of the time, but adds nothing the grouped sentences don't already say |
| Keep it behind a setting, off by default | Unused code with a schema, check, migration and eval to maintain |
| Try a larger local model | More RAM next to Live for a feature that isn't needed |

## Consequences

- Phase 2 ends with no LLM in the product. The changes view is deterministic and always correct.
- The eval did its job: it showed where the LLM earned its place (nowhere here) and moved the work into code. The code and eval results are in the git history (PR #2) if a use appears.
- ADR 0004 ("AI only where needed") is now applied by measurement rather than up front.
