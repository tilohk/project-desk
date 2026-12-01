# 0004. AI only where needed, always grounded

- **Status:** accepted
- **Date:** 2026-12-01

## Context

Many values the platform shows (tempo, sizes, clipping, loudness, frequency balance) can be read or measured exactly. LLMs are slower, cost money and can be wrong. Using them for these values would make the system worse, not better.

## Decision

1. Anything that can be parsed or measured is done in code.
2. An LLM is used only to turn facts produced by code into readable text, or to make suggestions that a human confirms.
3. Every LLM feature has four parts before it counts as done:
   - a strict output schema,
   - a grounding check in code (every claim references an existing fact; numbers match),
   - a fallback that works without the LLM,
   - an eval set that runs in CI.
4. Issues marked as an artistic choice are removed in code before the LLM sees anything. Suppression is never done with prompt instructions.
5. No creative or arrangement suggestions.

## Alternatives considered

| Option | Why not |
|---|---|
| Let the LLM analyze raw project data directly | Not verifiable, expensive, and it can invent changes |
| Suppress issues through the prompt | Not reliable; a filter in code is |

## Consequences

More code per AI feature, but every AI output can be checked and measured. This is the core story of the case study.
