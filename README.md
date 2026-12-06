# Project desk

A local-first platform that keeps track of my Ableton Live projects: what changed between saves, how projects are grouped into releases, and what is technically wrong with a mix.

It is also a case study in AI integration: every AI feature had to beat plain code in a measured eval, or it was removed. The write-up is on my portfolio: [project desk](https://www.tilohk.dev/projects/project-desk).

## What it does

- **Registers every Live Set** in the watched folders, with each save and Ableton backup as a version, and shows what changed between saves in one sentence per kind of change.
- **Checks each set** like a linter: missing samples, gain on the Main and track faders, a missing limiter once a project is in mixing, switched-off or empty tracks ([ADR 0009](docs/adr/0009-project-checks.md)).
- **Measures recorded takes** from [audio_monitor](https://github.com/tilohk/audio_monitor): loudness (EBU R128), true peak, clipping with time ranges, spectral balance against my references, low-end stereo width and phase ([ADR 0010](docs/adr/0010-recording-take-contract.md), [ADR 0011](docs/adr/0011-audio-analysis.md)).
- **Lets me mark an issue as an artistic choice.** It stays hidden until a later take is clearly worse than the value I accepted ([ADR 0012](docs/adr/0012-artistic-choices-and-report.md)).
- **Recommends technical fixes** from a fixed list of actions that only cut or lower, one fix per shared cause, aimed at the likely tracks ([ADR 0013](docs/adr/0013-recommendations.md)).
- **Suggests tags** from my own tags on the most similar projects ([ADR 0014](docs/adr/0014-tag-suggestions.md)).

Notes, tags and releases are plain create, edit and delete.

## What the evals decided

A local model (qwen3:8b in Ollama) was built, measured and removed three times, and code was kept:

| Feature | Model | Code | ADR |
|---|---|---|---|
| Change summaries | 84% passed the checks on 4–10 changes, at most 33% on longer diffs | Grouped sentences, correct on all 428 real save pairs | [0008](docs/adr/0008-drop-ai-change-summaries.md) |
| Report on open issues | 70% grounded against a 90% gate, 83 s per report | A sorted list of the open issues | [0012](docs/adr/0012-artistic-choices-and-report.md) |
| Recommendations | Expected-fix recall 0.53, a wrong fix in 31% of answers | Recall 0.66 with no wrong fixes, 1.00 after its one win moved into code | [0013](docs/adr/0013-recommendations.md) |

Tag suggestions were built in code from the start (0.53 precision vs 0.39 for my most common tags, [ADR 0014](docs/adr/0014-tag-suggestions.md)), and an MCP server was deferred because it would send project data to a cloud model ([ADR 0015](docs/adr/0015-no-mcp-server-for-now.md)).

More: [the plan](docs/PLAN.md), the [decision records](docs/adr/), the [threat model](docs/threat-model.md) and the [AI development log](docs/ai-dev-log.md).

## Running it

Requires [uv](https://docs.astral.sh/uv/) (it installs the right Python version) and Node 24 for the UI (pinned in `mise.toml`).

1. Tell it where your Live Sets are. Copy `.env.example` to `.env` and set the folders:

   ```bash
   cp .env.example .env
   ```

2. Build the web UI once:

   ```bash
   cd ui && npm ci && npm run build && cd ..
   ```

3. Start it:

   ```bash
   uv run project-desk
   ```

Open http://127.0.0.1:8765. The first start scans all sets and imports their backups (about a minute for ~80 sets with ~500 backups), then follows changes as you save in Ableton. The database lives in `~/Library/Application Support/project-desk`.

## Development

```bash
uv sync
```

```bash
uv run pre-commit install
```

API docs: http://127.0.0.1:8765/docs. See [CLAUDE.md](CLAUDE.md) for all development commands.
