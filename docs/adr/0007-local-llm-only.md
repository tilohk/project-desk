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
