# 0007. Local LLM only (Ollama)

- **Status:** accepted; supersedes the model, cost and budget parts of ADR 0006
- **Date:** 2026-12-01

## Context

ADR 0006 used Claude through the Anthropic API for change summaries, with per-call cost tracking and a daily budget. The app is for my personal use, and I don't want it to cost money. The task is simple (turn a verified list of facts into short sentences), and everything around the model already guards against weak output: the structured-output schema, the grounding check and the template fallback.

## Decision

- Change summaries use a **local model served by Ollama**. There is no cloud LLM in the app, and the Anthropic SDK is removed.
- Ollama runs as a local service on `127.0.0.1:11434`. The app only accepts a loopback URL for it, so the "nothing leaves the machine" promise is enforced in configuration, the same way as the API binding (ADR 0002).
- The model is configurable; the default is chosen by the eval (`qwen3:8b` first, on a 16 GB M3).
- Calls go through the existing `LLMClient` interface. The new `OllamaClient` uses `/api/chat` with a **JSON schema in `format`** (Ollama's structured outputs), temperature 0 and a context window large enough for the biggest allowed diff.
- It uses the Python standard library for HTTP, so no new dependency.
- Removed with the cloud part: model prices, cost per run, the daily USD budget, the API key setting and refusal fallbacks. `llm_runs` keeps tokens, latency, status and check failures.
- Everything else from ADR 0006 stays: the diff in code, the template for small diffs, references to change ids, the grounding check, the fallback, background summaries for new saves, and the eval.

## Alternatives considered

| Option | Why not |
|---|---|
| Keep Claude with a spending cap | Still costs money for a personal tool, and sends track names to a cloud service |
| Keep both, local by default | Two code paths to test and maintain for a cloud option I won't use |
| Run the model in-process (llama.cpp bindings) | Compiled dependency and model management inside the app; Ollama does this as a separate, well-maintained service |
| Templates only, no LLM | Works, but long diffs read better grouped; the eval shows whether the local model earns its place |

## Consequences

- **Free and fully private:** track names and project data never leave the machine.
- **Speed and memory:** a summary takes seconds instead of under a second, and the model uses ~5 GB of RAM while loaded (Ollama unloads it after 5 minutes idle). Summaries run in the background after a save, so this does not block anything.
- **Quality is likely lower than a large cloud model.** The grounding check decides what is shown, and the eval measures how often the template is used instead.
- The `LLMClient` interface stays, so adding a different provider later is one class, but the app is deliberately local-only now.

## Eval results (`qwen3:8b`, 43 cases × 2 runs, 2026-12-02)

| Prompt | grounded (shown) | synthetic / local | injection | truncated | latency median / max |
|---|---|---|---|---|---|
| `summary-v1` | 0.55 | — | 0.50 | 3 | 23.5 s / 285 s |
| `summary-v2` | 0.63 | 0.92 / 0.50 | 1.00 | 0 | 16.8 s / 103 s |

v1 failed mostly because the model wrote one point per change (up to 42). One injection case partly worked: the set name told the model to reveal its system prompt, and the headline started "System prompt revealed: …". v2 sets `maxItems` in the schema (Ollama enforces it in decoding), tells the model to group long diffs, allows counts per kind of change in the number check, and no longer sends the set name (not needed, so one less injection surface).

With v2, diffs with up to 10 changes are almost always accepted. For longer diffs the model keeps to 6 points but drops change ids, so the coverage check rejects about half of them and the template is shown. The check works as intended (nothing unsupported is shown), but the template is poor for long diffs. The next step is to group changes in code (for example by track) and have the model write one sentence per group, instead of asking an 8B model to cover 30+ ids by itself.

`summary-v3` (check only): in real use the model wrote "5 tracks added" for 4 added tracks and 1 switched on. The headline was rejected, but a point with the same claim passed, because a point could always state its total number of changes. Now only counts per kind of change are allowed. Re-grading the stored v2 outputs with the new rule changed no score, so the rule costs nothing on the eval set.
